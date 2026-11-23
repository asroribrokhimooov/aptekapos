import type { NextConfig } from "next";

// Windows ilovasi (desktop/) uchun: panel statik fayllarga yig'iladi (web/out) va uni backend o'zi beradi.
const desktop = process.env.APTEKA_DESKTOP === "1";

const nextConfig: NextConfig = {
  // API o'sha serverning o'zida (nisbiy manzil); .next ga tegmaydi — Kassa.bat/pnpm start bilan ishlash buzilmaydi
  ...(desktop ? { output: "export" as const, trailingSlash: true, distDir: ".next-desktop", env: { NEXT_PUBLIC_API_URL: "" } } : {}),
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
