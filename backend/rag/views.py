from pathlib import Path
from django.conf import settings
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import Document, DocumentChunk
from .serializers import (
    ChatSerializer,
    DocumentSerializer,
    DocumentUploadSerializer,
    EmailOrUsernameTokenObtainPairSerializer,
    RegisterSerializer,
    UserSerializer,
)
from .text_processing import SUPPORTED_EXTENSIONS, build_answer, chunk_text, extract_text, rank_chunks, tokenize


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]


class EmailOrUsernameTokenObtainPairView(TokenObtainPairView):
    serializer_class = EmailOrUsernameTokenObtainPairSerializer


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class DocumentListView(generics.ListAPIView):
    serializer_class = DocumentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Document.objects.filter(owner=self.request.user).prefetch_related("chunks")


class DocumentUploadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        uploaded_file = serializer.validated_data["file"]
        suffix = Path(uploaded_file.name).suffix.lower()

        if suffix not in SUPPORTED_EXTENSIONS:
            return Response({"detail": "Only .txt, .pdf, and .docx files are supported."}, status=status.HTTP_400_BAD_REQUEST)

        max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if uploaded_file.size > max_size:
            return Response({"detail": f"File must be {settings.MAX_UPLOAD_SIZE_MB}MB or smaller."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            text = extract_text(uploaded_file)
        except Exception as exc:
            return Response({"detail": f"Could not read file: {exc}"}, status=status.HTTP_400_BAD_REQUEST)

        chunks = chunk_text(text)
        if not chunks:
            return Response({"detail": "No readable text was found in this file."}, status=status.HTTP_400_BAD_REQUEST)

        uploaded_file.seek(0)
        document = Document.objects.create(owner=request.user, title=uploaded_file.name, file=uploaded_file, text=text)
        DocumentChunk.objects.bulk_create(
            [
                DocumentChunk(
                    document=document,
                    position=index,
                    content=content,
                    token_count=len(tokenize(content)),
                )
                for index, content in enumerate(chunks, start=1)
            ]
        )

        return Response(DocumentSerializer(document).data, status=status.HTTP_201_CREATED)


class DocumentDeleteView(generics.DestroyAPIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Document.objects.filter(owner=self.request.user)


class ChatView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChatSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        document_id = serializer.validated_data["document_id"]
        question = serializer.validated_data["question"]
        if document_id == 0:
            chunks = list(DocumentChunk.objects.filter(document__owner=request.user))
            document = None
        else:
            try:
                document = Document.objects.get(id=document_id, owner=request.user)
                chunks = list(document.chunks.all())
            except Document.DoesNotExist:
                return Response({"detail": "Document not found."}, status=status.HTTP_404_NOT_FOUND)

        ranked = rank_chunks(question, chunks)
        result = build_answer(question, ranked, chunks)
        result["document"] = DocumentSerializer(document).data if document else None
        return Response(result)
