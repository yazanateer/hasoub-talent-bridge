import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import { APPLICATION_STATUSES } from "@/lib/applications/schemas";

afterEach(async () => {
  await i18n.changeLanguage("en");
});

describe("ApplicationStatusBadge", () => {
  it.each(APPLICATION_STATUSES)(
    "conveys %s by text with a decorative icon, not by colour alone",
    (status) => {
      render(<ApplicationStatusBadge status={status} />);
      const badge = screen.getByTestId("application-status");
      expect(badge).toHaveAttribute("data-status", status);
      expect(badge.textContent?.trim().length).toBeGreaterThan(0);
      const icon = badge.querySelector("svg");
      expect(icon).not.toBeNull();
      expect(icon).toHaveAttribute("aria-hidden", "true");
    },
  );

  it("gives every status a distinct label in each language", async () => {
    for (const language of ["en", "ar", "he"]) {
      await i18n.changeLanguage(language);
      const labels = APPLICATION_STATUSES.map((status) =>
        i18n.t(`applications.status.${status}`),
      );
      expect(new Set(labels).size).toBe(APPLICATION_STATUSES.length);
      for (const [index, label] of labels.entries()) {
        expect(label).not.toContain("applications.status");
        if (language !== "en") {
          expect(label).not.toBe(APPLICATION_STATUSES[index]);
        }
      }
    }
  });

  it("renders the label in the active language", async () => {
    await i18n.changeLanguage("ar");
    render(<ApplicationStatusBadge status="Submitted" />);
    expect(screen.getByTestId("application-status")).toHaveTextContent(
      "تم التقديم",
    );
  });
});
