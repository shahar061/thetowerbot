import { SelectedExportReport } from "@/components/game-export/GameExportReports";

export default function HistoryPage(): React.JSX.Element {
  return <div className="space-y-6">
    <h1 className="text-3xl font-semibold tracking-tight">History</h1>
    <SelectedExportReport section="journal" />
  </div>;
}
