import axios from "axios";

export interface RetrievedChunk {
  content: string;
  score: number;
  source?: string;
  doc_id?: string;
}

const ragClient = axios.create({
  baseURL: "/rag",
});

export async function uploadFile(file: File): Promise<{
  doc_id: string;
  status: string;
  message: string;
}> {
  const formData = new FormData();
  formData.append("file", file);
  const res = await ragClient.post("/ingest/file", formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return res.data;
}

export async function uploadText(
  content: string,
  title?: string
): Promise<{ doc_id: string; status: string }> {
  const res = await ragClient.post("/ingest/text", { content, title });
  return res.data;
}

export async function getDocStatus(
  docId: string
): Promise<{ status: string; error_msg?: string }> {
  const res = await ragClient.get(`/ingest/${docId}/status`);
  return res.data;
}

export async function deleteDoc(docId: string): Promise<void> {
  await ragClient.delete(`/documents/${docId}`);
}

export async function query(
  q: string,
  topK = 5,
  useGraph = false
): Promise<{ chunks: RetrievedChunk[] }> {
  const res = await ragClient.post("/retrieve", {
    query: q,
    top_k: topK,
    use_reranker: false,
    use_graph: useGraph,
  });
  return res.data;
}
