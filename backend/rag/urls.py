from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    ChatView,
    DocumentDeleteView,
    DocumentListView,
    DocumentUploadView,
    EmailOrUsernameTokenObtainPairView,
    MeView,
    RegisterView,
)


urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="register"),
    path("auth/me/", MeView.as_view(), name="me"),
    path("auth/token/", EmailOrUsernameTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("documents/", DocumentListView.as_view(), name="documents"),
    path("documents/upload/", DocumentUploadView.as_view(), name="document_upload"),
    path("documents/<int:pk>/", DocumentDeleteView.as_view(), name="document_delete"),
    path("chat/", ChatView.as_view(), name="chat"),
]
