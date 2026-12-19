"use client";

import { useRef, useState } from "react";
import { ImagePlus, Pill, Trash2 } from "lucide-react";
import { api, type Product } from "@/lib/api";
import { cn } from "@/lib/utils";

export type ProductImageData = { thumb: string; full: string };

/** Rasmni brauzerning o'zida kichraytiradi: serverga yengil WebP (yoki JPEG) boradi. */
async function shrink(file: File, max: number, quality: number): Promise<string> {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("Rasmni oʻqib boʻlmadi"));
      el.src = url;
    });
    const scale = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
    const w = Math.max(1, Math.round(img.naturalWidth * scale));
    const h = Math.max(1, Math.round(img.naturalHeight * scale));
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Rasmni qayta ishlab boʻlmadi");
    ctx.fillStyle = "#fff"; // shaffof PNG qora fonga tushmasin
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(img, 0, 0, w, h);
    const webp = canvas.toDataURL("image/webp", quality);
    return webp.startsWith("data:image/webp") ? webp : canvas.toDataURL("image/jpeg", quality);
  } finally {
    URL.revokeObjectURL(url);
  }
}

export async function readProductImage(file: File): Promise<ProductImageData> {
  if (!file.type.startsWith("image/")) throw new Error("Rasm faylini tanlang (JPG, PNG, WebP)");
  if (file.size > 15 * 1024 * 1024) throw new Error("Rasm 15 MB dan katta");
  const [thumb, full] = await Promise.all([shrink(file, 160, 0.78), shrink(file, 720, 0.84)]);
  return { thumb, full };
}

export function saveProductImage(id: number, img: ProductImageData | null) {
  return img ? api.put<Product>(`/api/products/${id}/image`, img) : api.del<Product>(`/api/products/${id}/image`);
}

/** Ro'yxatdagi kichik rasm; rasm bo'lmasa — nomning bosh harfi. */
export function ProductThumb({ src, name, className }: { src?: string | null; name: string; className?: string }) {
  return (
    <span className={cn("relative grid size-12 shrink-0 place-items-center overflow-hidden rounded-xl bg-sunken text-muted ring-1 ring-line/70", className)}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element -- data URL, optimizatsiya kerak emas
        <img width={160} height={160} src={src} alt="" className="size-full object-cover" loading="lazy" decoding="async" />
      ) : (
        <span className="flex flex-col items-center leading-none">
          <Pill className="size-4 opacity-60" aria-hidden />
          <span className="mt-0.5 text-[11px] font-semibold uppercase">{name.trim().slice(0, 2)}</span>
        </span>
      )}
    </span>
  );
}

/** Rasm tanlash: bosib yoki sudrab tashlab; ko'rinish, almashtirish, olib tashlash. */
export function ImagePicker({ value, onChange, disabled, className }: { value: string | null; onChange: (img: ProductImageData | null) => void; disabled?: boolean; className?: string }) {
  const ref = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      onChange(await readProductImage(file));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div
        role="button"
        tabIndex={disabled ? -1 : 0}
        aria-label={value ? "Rasmni almashtirish" : "Rasm qoʻshish"}
        aria-disabled={disabled}
        onClick={() => !disabled && ref.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && !disabled && (e.preventDefault(), ref.current?.click())}
        onDragOver={(e) => (e.preventDefault(), !disabled && setDrag(true))}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          if (!disabled) pick(e.dataTransfer.files[0]);
        }}
        className={cn(
          "group relative grid aspect-square w-full cursor-pointer place-items-center overflow-hidden rounded-2xl border border-dashed border-line bg-sunken text-muted transition-colors",
          drag && "border-brass bg-brass/10",
          disabled && "cursor-default",
          !disabled && "hover:border-ink/40",
          busy && "animate-pulse",
        )}
      >
        {value ? (
          // eslint-disable-next-line @next/next/no-img-element -- data URL
          <img width={160} height={160} src={value} alt="Tovar rasmi" className="size-full object-cover" />
        ) : (
          <span className="flex flex-col items-center gap-1.5 px-3 text-center text-[12.5px]">
            <ImagePlus className="size-6" aria-hidden />
            {busy ? "Tayyorlanmoqda…" : disabled ? "Rasm yoʻq" : "Rasm qoʻshish"}
            {!disabled && !busy && <span className="text-[11px] opacity-70">bosing yoki sudrab tashlang</span>}
          </span>
        )}
        {value && !disabled && <span className="absolute inset-x-0 bottom-0 bg-black/45 py-1 text-center text-[12px] text-white opacity-0 transition-opacity group-hover:opacity-100">Almashtirish</span>}
      </div>
      {value && !disabled && (
        <button type="button" onClick={() => onChange(null)} className="flex cursor-pointer items-center justify-center gap-1 text-[12px] text-muted hover:text-sale">
          <Trash2 className="size-3.5" /> Rasmni olib tashlash
        </button>
      )}
      {error && <span className="text-[12px] text-sale">{error}</span>}
      <input ref={ref} type="file" accept="image/*" className="hidden" onChange={(e) => (pick(e.target.files?.[0]), (e.target.value = ""))} />
    </div>
  );
}
