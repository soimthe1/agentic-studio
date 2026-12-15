// "Get this tool" (agreement step): a right drawer in two stages. Stage 1: the ways to get it (recommended first).
// Stage 2: that way's form in the same drawer - find it in my systems, connect a new system (its address), or let AI
// write a tool (tested, then an administrator approves). "Continue without it" is always at the bottom.
import { Cable, Search, Sparkles } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Connect } from "../pages/Tools";
import { Drawer, DrawerChoices } from "./Drawer";
import { AutoTool, WriteTool } from "./PlanPanels";

type Way = "find" | "connect" | "write";
type Props = { need: string; canWrite: boolean; designId: string; send: (text: string) => void; onClose: () => void; onSkip: () => void };

export function ToolDrawer({ need, canWrite, send, onClose, onSkip }: Props) {
  const { t } = useTranslation();
  const [way, setWay] = useState<Way | null>(null);
  const items = [
    { key: "find" as const, icon: <Search />, title: t("drawer.findTitle"), text: t("drawer.findText"), badge: t("drawer.recommended") },
    { key: "connect" as const, icon: <Cable />, title: t("drawer.connectTitle"), text: t("drawer.connectText") },
    ...(canWrite ? [{ key: "write" as const, icon: <Sparkles />, title: t("drawer.writeTitle"), text: t("drawer.writeText") }] : []),
  ];
  const chosen = items.find((x) => x.key === way);
  return (
    <Drawer title={chosen ? chosen.title : t("drawer.title")} subtitle={need} onClose={onClose} onBack={way ? () => setWay(null) : undefined}
      footer={<button className="btn ghost" onClick={() => { onSkip(); onClose(); }}>{t("drawer.skip")}</button>}>
      {!way && <DrawerChoices items={items} onPick={setWay} />}
      {way === "find" && (
        <div className="drawer-stage">
          <p className="help">{t("drawer.findText")}</p>
          <AutoTool need={need} send={(x) => { send(x); onClose(); }} />
        </div>
      )}
      {way === "connect" && (
        <Connect need={need} back={null} embedded onDone={() => { send(t("drawer.connectedFor", { need })); onClose(); }} />
      )}
      {way === "write" && (
        <div className="drawer-stage">
          <p className="help">{t("drawer.writeText")}</p>
          <WriteTool need={need} />
        </div>
      )}
    </Drawer>
  );
}
