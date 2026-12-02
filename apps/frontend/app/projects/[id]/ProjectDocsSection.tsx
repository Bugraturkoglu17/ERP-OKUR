"use client";

import Link from "next/link";
import { Download, ExternalLink, FileText, FolderKanban } from "lucide-react";

export type StoreProjectDoc = {
  id: string;
  doc_type: string;
  doc_type_label: string;
  stage_name: string | null;
  file_name: string;
  mime_type: string | null;
  file_size_bytes: number;
  uploaded_by_name: string | null;
  uploaded_at: string | null;
  url: string | null;
};

export type StoreProjectDocGroup = {
  project_id: string;
  project_name: string;
  status: "active" | "completed" | "cancelled";
  documents: StoreProjectDoc[];
};

const STATUS: Record<StoreProjectDocGroup["status"], { label: string; cls: string }> = {
  active: { label: "Devam ediyor", cls: "bg-blue-50 text-blue-700 border-blue-200" },
  completed: { label: "Tamamlandı", cls: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  cancelled: { label: "İptal", cls: "bg-muted text-muted-foreground border-border" },
};

const formatSize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

const formatDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString("tr-TR", { day: "2-digit", month: "2-digit", year: "numeric" }) : "";

/**
 * Mağazanın projelerine (Projeler ekranı) eklenen belgeler — salt okunur.
 * Belgeler kopyalanmaz; silme ve değiştirme projenin kendi sayfasından yapılır.
 */
export default function ProjectDocsSection({ groups, projectHrefBase }: {
  groups: StoreProjectDocGroup[];
  /** Proje sayfasının kökü (ör. /manager/projeler). Yoksa proje adı bağlantısız gösterilir. */
  projectHrefBase: string | null;
}) {
  if (groups.length === 0) return null;
  return (
    <section className="space-y-3">
      <div className="flex items-center gap-2">
        <FolderKanban className="h-4 w-4 text-muted-foreground" />
        <h3 className="text-sm font-semibold text-foreground">Projelere eklenen belgeler</h3>
      </div>
      <p className="text-xs text-muted-foreground">
        Bu mağazanın projelerine yüklenen belgeler. Silme ve değiştirme projenin kendi sayfasından yapılır.
      </p>
      {groups.map((group) => {
        const status = STATUS[group.status] ?? STATUS.active;
        return (
          <div key={group.project_id} className="overflow-hidden rounded-xl border border-border bg-card">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/40 px-4 py-2.5">
              <div className="flex min-w-0 items-center gap-2">
                {projectHrefBase ? (
                  <Link href={`${projectHrefBase}/${group.project_id}`} className="flex min-w-0 items-center gap-1.5 text-sm font-semibold text-foreground hover:text-primary hover:underline">
                    <span className="truncate">{group.project_name}</span>
                    <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                  </Link>
                ) : (
                  <span className="truncate text-sm font-semibold text-foreground">{group.project_name}</span>
                )}
                <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${status.cls}`}>{status.label}</span>
              </div>
              <span className="text-xs text-muted-foreground">{group.documents.length} belge</span>
            </div>
            <ul className="divide-y divide-border">
              {group.documents.map((doc) => (
                <li key={doc.id} className="flex items-center gap-3 px-4 py-2.5">
                  <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-foreground">{doc.file_name}</p>
                    <p className="truncate text-[11px] text-muted-foreground">
                      {[doc.doc_type_label, doc.stage_name, doc.uploaded_by_name, formatDate(doc.uploaded_at), formatSize(doc.file_size_bytes)]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  </div>
                  {doc.url && (
                    <a href={doc.url} target="_blank" rel="noopener noreferrer" aria-label={`${doc.file_name} dosyasını aç`}
                      className="flex shrink-0 items-center gap-1 rounded-lg border border-border px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-muted">
                      <Download className="h-3.5 w-3.5" /> Aç
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </section>
  );
}
