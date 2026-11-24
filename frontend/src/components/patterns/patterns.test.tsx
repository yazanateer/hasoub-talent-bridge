import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import { ConfirmDialog } from "@/components/patterns/ConfirmDialog";
import { DataTable } from "@/components/patterns/DataTable";
import { SubmitButton } from "@/components/patterns/FormField";
import { ToastProvider } from "@/components/patterns/Toast";
import { useToast } from "@/components/patterns/toastContext";
import { Button } from "@/components/ui/button";

afterEach(() => {
  vi.useRealTimers();
  document.documentElement.dir = "ltr";
});

describe("DataTable (requirements 9.3, 9.4)", () => {
  const columns = [
    { id: "name", header: "Name", cell: (row: { n: string }) => row.n },
    { id: "city", header: "City", cell: () => "Haifa" },
  ];

  it("keeps start-aligned cells so right-to-left mirrors by direction", () => {
    document.documentElement.dir = "rtl";
    render(
      <DataTable
        columns={columns}
        rows={[{ n: "سارة" }]}
        rowKey={(row) => row.n}
        caption="People"
      />,
    );
    const region = screen.getByRole("region", { name: "People" });
    expect(region).toHaveClass("overflow-x-auto");
    for (const cell of screen.getAllByRole("columnheader")) {
      expect(cell).toHaveClass("text-start");
      expect(cell.className).not.toMatch(/text-(left|right)/);
    }
    expect(screen.getAllByRole("cell")[0]).toHaveTextContent("سارة");
  });
});

describe("ConfirmDialog (requirements 9.14-9.16)", () => {
  function setup() {
    const onConfirm = vi.fn();
    render(
      <ConfirmDialog
        trigger={<Button>Delete note</Button>}
        title="Delete the note?"
        description="The note about Sara will be deleted."
        actionLabel="Delete"
        onConfirm={onConfirm}
        destructive
      />,
    );
    return {
      onConfirm,
      trigger: screen.getByRole("button", { name: "Delete note" }),
    };
  }

  it("moves focus into the dialog and runs the action only on confirm", async () => {
    const { onConfirm, trigger } = setup();
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("alertdialog");
    await waitFor(() =>
      expect(dialog.contains(document.activeElement)).toBe(true),
    );
    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("closes on Escape without acting and returns focus to the trigger", async () => {
    const { onConfirm, trigger } = setup();
    trigger.focus();
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.keyDown(dialog, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument(),
    );
    expect(onConfirm).not.toHaveBeenCalled();
    await waitFor(() => expect(trigger).toHaveFocus());
  });
});

describe("SubmitButton (requirement 9.12)", () => {
  it("sends one request when activated twice while pending", () => {
    const send = vi.fn();
    function Form() {
      const [pending, setPending] = useState(false);
      return (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (pending) return;
            setPending(true);
            send();
          }}
        >
          <SubmitButton pending={pending} pendingLabel="Saving…">
            Save
          </SubmitButton>
        </form>
      );
    }
    render(<Form />);
    const button = screen.getByRole("button", { name: "Save" });
    fireEvent.click(button);
    fireEvent.click(screen.getByRole("button", { name: "Saving…" }));
    expect(send).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled();
  });
});

describe("toast (requirement 9.17)", () => {
  function Trigger() {
    const toast = useToast();
    return (
      <button type="button" onClick={() => toast({ message: "Saved" })}>
        go
      </button>
    );
  }

  it("announces the outcome and stays visible for at least 5 seconds", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "go" }));
    expect(screen.getByRole("status")).toHaveTextContent("Saved");
    act(() => vi.advanceTimersByTime(5_000));
    expect(screen.getByRole("status")).toHaveTextContent("Saved");
    act(() => vi.advanceTimersByTime(2_000));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("can be dismissed and leaves the page operable", () => {
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "go" }));
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "go" })).toBeEnabled();
  });
});
