import { TelegramSettings } from "@/components/TelegramSettings";
import Link from "next/link";

export default function SingleSettingsPage(): React.JSX.Element {
  return <div className="flex max-w-3xl flex-col gap-6">
    <TelegramSettings mode="single" />
    <section id="diagnostics" aria-labelledby="diagnostics-heading" className="rounded-lg border p-5">
      <h2 id="diagnostics-heading" className="font-heading text-base font-semibold">Diagnostics</h2>
      <p className="mt-1 text-sm text-muted-foreground">Review recorded bot errors and investigate issues.</p>
      <Link href="/errors/" className="mt-3 inline-flex text-sm font-medium text-primary hover:underline">Errors</Link>
    </section>
  </div>;
}
