import Link from "next/link";
import { SelectedExportReport } from "@/components/game-export/GameExportReports";

export default function LabsPage(): React.JSX.Element {
  return <div className="space-y-6">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-3xl font-semibold tracking-tight">Labs</h1>
      <Link href="/#lab-savings" className="text-sm text-primary underline underline-offset-4">Manage lab savings</Link>
    </div>
    <SelectedExportReport section="labs" />
  </div>;
}
