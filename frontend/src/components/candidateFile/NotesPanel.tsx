import { useState } from "react";
import { Trans, useTranslation } from "react-i18next";

import { NoteForm } from "@/components/candidateFile/NoteForm";
import { NoteTierBadge } from "@/components/candidateFile/NoteTierBadge";
import { Button } from "@/components/ui/button";
import {
  type AdminNote,
  errorMessage,
  NOTE_ERRORS,
} from "@/lib/candidateFile/candidateFileApi";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";
import {
  useCreateNote,
  useDeleteNote,
  useEditNote,
} from "@/lib/candidateFile/useNotes";

interface NotesPanelProps {
  recordId: string;
  notes: AdminNote[];
  /** The signed-in admin; only their own notes show edit and delete. */
  currentAccountId: string | undefined;
}

/** Both note tiers, each labelled, with add, edit and delete. HL_Admin only. */
export function NotesPanel({
  recordId,
  notes,
  currentAccountId,
}: NotesPanelProps) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const create = useCreateNote(recordId);
  const edit = useEditNote(recordId);
  const remove = useDeleteNote(recordId);
  const [editing, setEditing] = useState<string | null>(null);
  const failure = create.error ?? edit.error ?? remove.error;
  const failureMessage = failure
    ? errorMessage("notes", NOTE_ERRORS, failure)
    : null;

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t("notes.title")}</h2>
        <p className="text-muted-foreground text-sm">{t("notes.intro")}</p>
      </div>
      {failureMessage && (
        <p role="alert" className="text-destructive text-sm">
          {t(failureMessage.key, failureMessage.values)}
        </p>
      )}
      {notes.length === 0 ? (
        <p>{t("notes.empty")}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {notes.map((note) => {
            const own = note.author_identifier === currentAccountId;
            return (
              <li
                key={note.id}
                data-testid="admin-note"
                className="flex flex-col gap-2 rounded-lg border p-3"
              >
                <NoteTierBadge tier={note.tier} />
                {editing === note.id ? (
                  <NoteForm
                    id={`edit-${note.id}`}
                    fixedTier={note.tier}
                    initialBody={note.body}
                    pending={edit.isPending}
                    onCancel={() => setEditing(null)}
                    onSubmit={async ({ body }) => {
                      await edit.mutateAsync({ noteId: note.id, body });
                      setEditing(null);
                    }}
                  />
                ) : (
                  <p dir="auto" className="text-start whitespace-pre-line">
                    {note.body}
                  </p>
                )}
                <p className="text-muted-foreground text-sm">
                  <Trans
                    i18nKey="notes.meta"
                    values={{
                      author: note.author_identifier,
                      date: formatDateTime(note.created_at),
                    }}
                    components={{ bdi: <bdi /> }}
                  />
                  {note.updated_at !== note.created_at && (
                    <span className="ms-2">({t("notes.edited")})</span>
                  )}
                </p>
                {own && editing !== note.id && (
                  <div className="flex gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setEditing(note.id)}
                    >
                      {t("notes.edit")}
                    </Button>
                    <Button
                      type="button"
                      variant="destructive"
                      size="sm"
                      disabled={remove.isPending}
                      onClick={() =>
                        void remove.mutateAsync(note.id).catch(() => undefined)
                      }
                    >
                      {t("notes.delete")}
                    </Button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <div className="flex flex-col gap-2 rounded-lg border p-4">
        <h3 className="font-semibold">{t("notes.add")}</h3>
        <NoteForm
          id="new-note"
          pending={create.isPending}
          onSubmit={(note) => create.mutateAsync(note)}
        />
      </div>
    </section>
  );
}
