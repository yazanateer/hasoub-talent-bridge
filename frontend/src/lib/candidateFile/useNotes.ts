import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  createNote,
  deleteNote,
  editNote,
  type NoteInput,
} from "@/lib/candidateFile/candidateFileApi";
import { adminFileQueryKey } from "@/lib/candidateFile/useCandidateFile";

/** Every note change refreshes the file: its notes and its timeline. */
function useRefreshFile(recordId: string) {
  const queryClient = useQueryClient();
  return () =>
    queryClient.invalidateQueries({ queryKey: adminFileQueryKey(recordId) });
}

export function useCreateNote(recordId: string) {
  const refresh = useRefreshFile(recordId);
  return useMutation({
    mutationFn: (note: NoteInput) => createNote(recordId, note),
    onSuccess: refresh,
  });
}

export function useEditNote(recordId: string) {
  const refresh = useRefreshFile(recordId);
  return useMutation({
    mutationFn: ({ noteId, body }: { noteId: string; body: string }) =>
      editNote(recordId, noteId, body),
    onSuccess: refresh,
  });
}

export function useDeleteNote(recordId: string) {
  const refresh = useRefreshFile(recordId);
  return useMutation({
    mutationFn: (noteId: string) => deleteNote(recordId, noteId),
    onSuccess: refresh,
  });
}
