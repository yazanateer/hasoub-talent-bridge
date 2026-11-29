import { MessageCircleQuestion } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  AssistantPanel,
  type AssistantTurn,
} from "@/components/assistant/AssistantPanel";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTrigger } from "@/components/ui/sheet";
import { useAssistantStatus } from "@/lib/assistant/useAssistantStatus";
import type { Role } from "@/lib/auth/authApi";

/**
 * The Assistant's entry point in the shell header (ai-help-assistant 1.1),
 * hidden while the status loads, when switched off (5.5) or when the status
 * cannot be read (8.2). The conversation lives here, in component state only,
 * so closing the panel keeps it and signing out (which unmounts the shell's
 * signed-in header) clears it (1.4, 6.1).
 */
export function AssistantButton({ role }: { role: Role }) {
  const { t } = useTranslation();
  const { available, status } = useAssistantStatus();
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<AssistantTurn[]>([]);
  // Opening the panel puts the cursor in the question box (1.1).
  const input = useRef<HTMLTextAreaElement>(null);
  if (!available || !status) return null;
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger
        render={
          <Button
            variant="ghost"
            size="lg"
            className="max-sm:min-w-10"
            data-testid="assistant-button"
          />
        }
      >
        <MessageCircleQuestion aria-hidden="true" data-icon="inline-start" />
        <span className="max-sm:sr-only">{t("assistant.button")}</span>
      </SheetTrigger>
      <SheetContent
        side="right"
        closeLabel={t("assistant.close")}
        initialFocus={input}
        className="gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-md"
      >
        <AssistantPanel
          role={role}
          status={status}
          turns={turns}
          inputRef={input}
          onAnswered={(turn) => setTurns((all) => [...all, turn])}
          onNavigate={() => setOpen(false)}
        />
      </SheetContent>
    </Sheet>
  );
}
