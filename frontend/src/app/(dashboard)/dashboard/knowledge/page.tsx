"use client";

import { useState, useRef, useCallback } from "react";
import { Upload, X, Search, ChevronDown, ChevronUp, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  uploadFile,
  getDocStatus,
  deleteDoc,
  query,
  RetrievedChunk,
} from "@/lib/api/rag";

type DocStatus = "pending" | "processing" | "indexed" | "failed";

interface DocItem {
  doc_id: string;
  name: string;
  status: DocStatus;
  error_msg?: string;
}

const STATUS_COLORS: Record<DocStatus, string> = {
  indexed: "text-green-400 bg-green-400/10",
  failed: "text-red-400 bg-red-400/10",
  pending: "text-yellow-400 bg-yellow-400/10",
  processing: "text-yellow-400 bg-yellow-400/10",
};

const STATUS_LABELS: Record<DocStatus, string> = {
  indexed: "已索引",
  failed: "失败",
  pending: "等待中",
  processing: "处理中",
};

const ACCEPTED = ".pdf,.docx,.txt,.xlsx,.csv,.pptx,.html,.md";

export default function KnowledgePage() {
  const [docs, setDocs] = useState<DocItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [queryText, setQueryText] = useState("");
  const [useGraph, setUseGraph] = useState(false);
  const [queryLoading, setQueryLoading] = useState(false);
  const [queryError, setQueryError] = useState("");
  const [chunks, setChunks] = useState<RetrievedChunk[]>([]);
  const [expandedIdx, setExpandedIdx] = useState<number | null>(null);

  const pollStatus = useCallback((doc_id: string) => {
    const interval = setInterval(async () => {
      try {
        const res = await getDocStatus(doc_id);
        const status = res.status as DocStatus;
        setDocs((prev) =>
          prev.map((d) =>
            d.doc_id === doc_id
              ? { ...d, status, error_msg: res.error_msg }
              : d
          )
        );
        if (status === "indexed" || status === "failed") {
          clearInterval(interval);
        }
      } catch {
        clearInterval(interval);
      }
    }, 2000);
  }, []);

  const handleFiles = useCallback(
    async (files: FileList | null) => {
      if (!files || files.length === 0) return;
      setUploading(true);
      for (const file of Array.from(files)) {
        try {
          const res = await uploadFile(file);
          const newDoc: DocItem = {
            doc_id: res.doc_id,
            name: file.name,
            status: (res.status as DocStatus) || "processing",
          };
          setDocs((prev) => [newDoc, ...prev]);
          pollStatus(res.doc_id);
        } catch (err) {
          console.error("Upload failed:", err);
        }
      }
      setUploading(false);
    },
    [pollStatus]
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      handleFiles(e.dataTransfer.files);
    },
    [handleFiles]
  );

  const handleDelete = async (doc_id: string) => {
    try {
      await deleteDoc(doc_id);
      setDocs((prev) => prev.filter((d) => d.doc_id !== doc_id));
    } catch (err) {
      console.error("Delete failed:", err);
    }
  };

  const handleQuery = async () => {
    if (!queryText.trim()) return;
    setQueryLoading(true);
    setQueryError("");
    setChunks([]);
    try {
      const res = await query(queryText.trim(), 5, useGraph);
      setChunks(res.chunks || []);
    } catch (err: unknown) {
      const msg =
        err instanceof Error ? err.message : "查询失败，请稍后重试";
      setQueryError(msg);
    } finally {
      setQueryLoading(false);
    }
  };

  return (
    <div className="flex flex-col lg:flex-row gap-4 h-full p-4 min-h-0">
      {/* Left: Upload & Doc List */}
      <div className="flex flex-col gap-4 w-full lg:w-80 shrink-0">
        {/* Upload Zone */}
        <div
          onClick={() => !uploading && fileInputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={handleDrop}
          className={cn(
            "flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-8 cursor-pointer transition-colors",
            dragOver
              ? "border-blue-500 bg-blue-500/10"
              : "border-slate-700 bg-[#141c2e] hover:border-blue-600 hover:bg-blue-600/5"
          )}
        >
          {uploading ? (
            <>
              <Loader2 className="w-8 h-8 text-blue-400 animate-spin" />
              <p className="text-sm text-slate-400">正在处理...</p>
            </>
          ) : (
            <>
              <Upload className="w-8 h-8 text-slate-500" />
              <p className="text-sm text-slate-400 text-center">
                点击或拖拽上传文件
              </p>
              <p className="text-xs text-slate-600">
                支持 PDF / DOCX / TXT / XLSX / CSV / PPTX / HTML / MD
              </p>
            </>
          )}
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept={ACCEPTED}
          multiple
          className="hidden"
          onChange={(e) => handleFiles(e.target.files)}
        />

        {/* Doc List */}
        <div className="flex flex-col gap-2 flex-1 overflow-y-auto">
          {docs.length === 0 && (
            <p className="text-xs text-slate-600 text-center mt-4">
              暂无文档，请上传
            </p>
          )}
          {docs.map((doc) => (
            <div
              key={doc.doc_id}
              className="flex items-center gap-2 bg-[#141c2e] border border-slate-800 rounded-xl px-3 py-2"
            >
              <div className="flex-1 min-w-0">
                <p className="text-sm text-slate-200 truncate">{doc.name}</p>
                <div className="flex items-center gap-1 mt-0.5">
                  {(doc.status === "pending" || doc.status === "processing") && (
                    <Loader2 className="w-3 h-3 text-yellow-400 animate-spin" />
                  )}
                  <span
                    className={cn(
                      "text-xs px-1.5 py-0.5 rounded",
                      STATUS_COLORS[doc.status]
                    )}
                  >
                    {STATUS_LABELS[doc.status]}
                  </span>
                  {doc.error_msg && (
                    <span className="text-xs text-red-400 truncate">
                      {doc.error_msg}
                    </span>
                  )}
                </div>
              </div>
              <button
                onClick={() => handleDelete(doc.doc_id)}
                className="shrink-0 p-1 rounded text-slate-600 hover:text-red-400 hover:bg-red-400/10 transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Right: Query */}
      <div className="flex flex-col flex-1 gap-4 min-w-0">
        {/* Search Bar */}
        <div className="bg-[#141c2e] border border-slate-800 rounded-xl p-4 flex flex-col gap-3">
          <div className="flex gap-2">
            <input
              type="text"
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleQuery()}
              placeholder="输入查询内容..."
              className="flex-1 bg-[#0a0e1a] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200 placeholder-slate-600 focus:outline-none focus:border-blue-500"
            />
            <button
              onClick={handleQuery}
              disabled={queryLoading || !queryText.trim()}
              className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm rounded-lg transition-colors"
            >
              {queryLoading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Search className="w-4 h-4" />
              )}
              查询
            </button>
          </div>
          {/* GraphRAG toggle */}
          <label className="flex items-center gap-2 cursor-pointer w-fit">
            <div
              onClick={() => setUseGraph((v) => !v)}
              className={cn(
                "w-8 h-4 rounded-full transition-colors relative",
                useGraph ? "bg-blue-600" : "bg-slate-700"
              )}
            >
              <div
                className={cn(
                  "absolute top-0.5 w-3 h-3 rounded-full bg-white transition-transform",
                  useGraph ? "translate-x-4" : "translate-x-0.5"
                )}
              />
            </div>
            <span className="text-xs text-slate-400">启用 GraphRAG</span>
          </label>
        </div>

        {/* Results */}
        <div className="flex flex-col gap-2 flex-1 overflow-y-auto">
          {queryError && (
            <div className="bg-red-500/10 border border-red-500/30 rounded-xl px-4 py-3 text-sm text-red-400">
              {queryError}
            </div>
          )}
          {!queryError && chunks.length === 0 && !queryLoading && (
            <p className="text-xs text-slate-600 text-center mt-8">
              输入查询内容后点击查询
            </p>
          )}
          {chunks.map((chunk, idx) => {
            const expanded = expandedIdx === idx;
            return (
              <div
                key={idx}
                className="bg-[#141c2e] border border-slate-800 rounded-xl p-4"
              >
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xs font-mono text-blue-400 bg-blue-400/10 px-2 py-0.5 rounded">
                    {chunk.score.toFixed(3)}
                  </span>
                  {chunk.source && (
                    <span className="text-xs text-slate-500 bg-slate-800 px-2 py-0.5 rounded truncate max-w-[200px]">
                      {chunk.source}
                    </span>
                  )}
                </div>
                <p
                  className={cn(
                    "text-sm text-slate-300 leading-relaxed whitespace-pre-wrap break-words",
                    !expanded && "line-clamp-3"
                  )}
                >
                  {chunk.content}
                </p>
                <button
                  onClick={() => setExpandedIdx(expanded ? null : idx)}
                  className="mt-1 flex items-center gap-1 text-xs text-slate-500 hover:text-slate-300 transition-colors"
                >
                  {expanded ? (
                    <>
                      <ChevronUp className="w-3 h-3" /> 收起
                    </>
                  ) : (
                    <>
                      <ChevronDown className="w-3 h-3" /> 展开
                    </>
                  )}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
