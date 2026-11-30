import type { PaginationMeta } from "@/types/api";

interface PaginationBarProps {
  meta: PaginationMeta;
  onPageChange: (page: number) => void;
  disabled?: boolean;
}

export function PaginationBar({ meta, onPageChange, disabled = false }: PaginationBarProps) {
  const start = meta.total === 0 ? 0 : (meta.page - 1) * meta.page_size + 1;
  const end = Math.min(meta.page * meta.page_size, meta.total);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50/70 px-4 py-3 text-xs text-slate-600">
      <div>
        Showing <span className="font-semibold text-slate-900">{start}</span>–
        <span className="font-semibold text-slate-900">{end}</span> of{" "}
        <span className="font-semibold text-slate-900">{meta.total}</span>
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={disabled || meta.page <= 1}
          onClick={() => onPageChange(meta.page - 1)}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Previous
        </button>
        <span className="px-1 text-slate-700">
          Page <span className="font-semibold">{meta.page}</span> of{" "}
          <span className="font-semibold">{Math.max(meta.total_pages, 1)}</span>
        </span>
        <button
          type="button"
          disabled={disabled || meta.page >= meta.total_pages}
          onClick={() => onPageChange(meta.page + 1)}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Next
        </button>
      </div>
    </div>
  );
}
