import type { NextConfig } from "next";

// Windows ilovasi (desktop/) uchun: panel statik fayllarga yig'iladi (web/out) va uni backend o'zi beradi.
// U holda xavfsizlik sarlavhalarini (CSP va boshqalar) backend qo'yadi.
const desktop = process.env.APTEKA_DESKTOP === "1";
// Cloudflare uchun statik panel (scripts/build-cloudflare.mjs); sarlavhalarni _headers fayli beradi.
const cloudflare = process.env.APTEKA_CLOUDFLARE === "1";

// Panel faqat o'z serveri va API bilan gaplashadi; boshqa saytga ulanish, ramkaga (iframe) joylash taqiqlangan.
const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const csp = [
  "default-src 'self'",
  // Next.js server rejimida sahifa ichidagi skriptlar (gidratsiya, mavzu) ishlashi uchun 'unsafe-inline' kerak
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "frame-src 'self' blob:",
  "font-src 'self' data:",
  `connect-src 'self' ${api} ${api.replace("localhost", "127.0.0.1")}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // API o'sha serverning o'zida (nisbiy manzil); .next ga tegmaydi — Kassa.bat/pnpm start bilan ishlash buzilmaydi
  ...(desktop
    ? { output: "export" as const, trailingSlash: true, distDir: ".next-desktop", env: { NEXT_PUBLIC_API_URL: "" } }
    : cloudflare
      ? { output: "export" as const, trailingSlash: true, distDir: ".next-cloudflare" }
      : { headers: async () => [{ source: "/:path*", headers: securityHeaders }] }),
  // Rasmlar istalgan hostdan (CDN, backend /media) kelishi mumkin — admin panelda optimizatsiya shart emas.
  images: { unoptimized: true },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
