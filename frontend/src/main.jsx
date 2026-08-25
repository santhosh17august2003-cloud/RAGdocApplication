import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { FileText, LogOut, MessageSquare, Send, Trash2, Upload } from "lucide-react";
import { apiFetch, clearTokens, getAccessToken, login, parseResponse, register } from "./api";
import "./styles.css";

function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ username: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // async function submit(event) {
  //   event.preventDefault();
  //   setError("");
  //   setLoading(true);
  //   try {
  //     if (mode === "register") {
  //       await register(form);
  //     }
  //     await login(form.username, form.password);
  //     onAuthenticated();
  //   } catch (err) {
  //     setError(err.message);
  //   } finally {
  //     setLoading(false);
  //   }
  // }
  async function submit(event) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      if (mode === "register") {
        await register(form);
        setMode("login");
        setForm((prev) => ({ ...prev, password: "" }));
      } else {
        await login(form.username, form.password);
        onAuthenticated();
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-shell">
      <section className="auth-panel">
        <div>
          <p className="eyebrow">Document-only answers</p>
          <h1>Local RAG</h1>
          <p className="lede">Upload a file, choose it, and ask questions. Responses are grounded only in your document text.</p>
        </div>

        <div className="mode-switch">
          <button className={mode === "login" ? "active" : ""} onClick={() => setMode("login")} type="button">Login</button>
          <button className={mode === "register" ? "active" : ""} onClick={() => setMode("register")} type="button">Register</button>
        </div>

        <form onSubmit={submit} className="auth-form">
          <label>
            {mode === "login" ? "Username or email" : "Username"}
            <input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required />
          </label>
          {mode === "register" && (
            <label>
              Email
              <input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            </label>
          )}
          <label>
            Password
            <input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
          </label>
          {error && <div className="error">{error}</div>}
          <button className="primary" disabled={loading} type="submit">{loading ? "Please wait" : mode === "login" ? "Login" : "Create account"}</button>
        </form>
      </section>
    </main>
  );
}

function App() {
  const [authenticated, setAuthenticated] = useState(Boolean(getAccessToken()));
  const [documents, setDocuments] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [status, setStatus] = useState("");
  const [uploading, setUploading] = useState(false);
  const selectedDocument = useMemo(() => {
    if (selectedId === "all") return { title: "All Documents" };
    return documents.find((doc) => String(doc.id) === String(selectedId));
  }, [documents, selectedId]);

  useEffect(() => {
    if (authenticated) loadDocuments();
  }, [authenticated]);

  async function loadDocuments() {
    try {
      const response = await apiFetch("/documents/");
      const data = await parseResponse(response);
      setDocuments(data);
      if (!selectedId && data.length) setSelectedId("all");
    } catch (err) {
      setStatus(err.message);
    }
  }

  async function uploadDocument(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    setUploading(true);
    setStatus("");
    try {
      const response = await apiFetch("/documents/upload/", { method: "POST", body });
      const doc = await parseResponse(response);
      setDocuments((current) => [doc, ...current]);
      setSelectedId(String(doc.id));
      setMessages([]);
    } catch (err) {
      setStatus(err.message);
    } finally {
      setUploading(false);
      event.target.value = "";
    }
  }

  async function deleteDocument(id) {
    setStatus("");
    try {
      const response = await apiFetch(`/documents/${id}/`, { method: "DELETE" });
      if (!response.ok && response.status !== 204) await parseResponse(response);
      const next = documents.filter((doc) => doc.id !== id);
      setDocuments(next);
      setSelectedId(next[0] ? "all" : "");
      setMessages([]);
    } catch (err) {
      setStatus(err.message);
    }
  }

  async function askQuestion(event) {
    event.preventDefault();
    if (!selectedId || !question.trim()) return;
    const asked = question.trim();
    setQuestion("");
    setMessages((current) => [...current, { role: "user", text: asked }]);
    try {
      const response = await apiFetch("/chat/", {
        method: "POST",
        body: JSON.stringify({ document_id: selectedId === "all" ? 0 : Number(selectedId), question: asked }),
      });
      const data = await parseResponse(response);
      setMessages((current) => [...current, { role: "bot", text: data.answer, confidence: data.confidence, sources: data.sources }]);
    } catch (err) {
      setMessages((current) => [...current, { role: "bot", text: err.message }]);
    }
  }

  function logout() {
    clearTokens();
    setAuthenticated(false);
    setDocuments([]);
    setMessages([]);
  }

  if (!authenticated) {
    return <AuthScreen onAuthenticated={() => setAuthenticated(true)} />;
  }

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div className="brand-row">
          <div>
            <p className="eyebrow">Private workspace</p>
            <h1>Local RAG</h1>
          </div>
          <button className="icon-button" onClick={logout} title="Logout" type="button"><LogOut size={18} /></button>
        </div>

        <label className="upload-box">
          <Upload size={22} />
          <span>{uploading ? "Uploading..." : "Upload .txt, .pdf, or .docx"}</span>
          <input type="file" accept=".txt,.pdf,.docx" onChange={uploadDocument} disabled={uploading} />
        </label>

        {status && <div className="error">{status}</div>}

        <div className="document-list">
          {documents.length > 0 && (
            <button key="all-docs" className={`document-item ${selectedId === "all" ? "active" : ""}`} onClick={() => { setSelectedId("all"); setMessages([]); }} type="button">
              <FileText size={18} />
              <span>
                <strong>All Documents</strong>
                <small>{documents.reduce((acc, doc) => acc + (doc.chunk_count || 0), 0)} chunks</small>
              </span>
            </button>
          )}
          {documents.map((doc) => (
            <button key={doc.id} className={`document-item ${String(doc.id) === String(selectedId) ? "active" : ""}`} onClick={() => { setSelectedId(String(doc.id)); setMessages([]); }} type="button">
              <FileText size={18} />
              <span>
                <strong>{doc.title}</strong>
                <small>{doc.chunk_count} chunks</small>
              </span>
              <Trash2 className="delete-icon" size={16} onClick={(event) => { event.stopPropagation(); deleteDocument(doc.id); }} />
            </button>
          ))}
        </div>
      </aside>

      <section className="chat-panel">
        <header className="chat-header">
          <div>
            <p className="eyebrow">Selected document</p>
            <h2>{selectedDocument ? selectedDocument.title : "Upload a document"}</h2>
          </div>
          <MessageSquare size={24} />
        </header>

        <div className="messages">
          {messages.length === 0 && (
            <div className="empty-state">
              <FileText size={36} />
              <h3>{selectedDocument ? (selectedId === "all" ? "Ask from all documents" : "Ask from this document") : "No document selected"}</h3>
              <p>{selectedDocument ? (selectedId === "all" ? "The answer will be built from all uploaded files." : "The answer will be built only from the uploaded file.") : "Upload a document to start."}</p>
            </div>
          )}
          {messages.map((message, index) => (
            <article key={`${message.role}-${index}`} className={`message ${message.role}`}>
              <p>{message.text}</p>
              {/* {message.role === "bot" && message.sources?.length > 0 && (
                <details>
                  <summary>Sources · confidence {message.confidence}</summary>
                  {message.sources.map((source) => (
                    <blockquote key={source.chunk_id}>{source.preview}</blockquote>
                  ))}
                </details>
              )} */}
            </article>
          ))}
        </div>

        <form className="ask-form" onSubmit={askQuestion}>
          <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask a question from the selected document" disabled={!selectedDocument} />
          <button className="primary icon-text" disabled={!selectedDocument || !question.trim()} type="submit"><Send size={18} />Ask</button>
        </form>
      </section>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
