import Link from "next/link";

export default function RetiredPage() {
  return (
    <section className="surface-card space-y-4 p-6">
      <h1 className="text-title text-2xl">Bu bo‘lim o‘chirilgan</h1>
      <Link href="/" className="font-semibold text-brass">Bosh sahifaga qaytish</Link>
    </section>
  );
}
