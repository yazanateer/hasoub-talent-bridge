import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import { renderWithProviders } from "@/test/renderWithProviders";

import { BrandMark } from "./BrandMark";

afterEach(async () => {
  await act(() => i18n.changeLanguage("en"));
});

function mark(container: HTMLElement) {
  const image = container.querySelector("img");
  if (!image) throw new Error("mark image not rendered");
  return image;
}

describe("BrandMark", () => {
  it("renders the product name as text", () => {
    renderWithProviders(<BrandMark to="/" />);
    expect(screen.getByText("Hasoub Talent Bridge")).toBeInTheDocument();
  });

  it("makes the mark decorative with an empty text alternative", () => {
    const { container } = renderWithProviders(<BrandMark to="/" />);
    expect(mark(container)).toHaveAttribute("alt", "");
  });

  it("keeps the name when the mark image fails to load", () => {
    const { container } = renderWithProviders(<BrandMark to="/" />);
    fireEvent.error(mark(container));
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("Hasoub Talent Bridge")).toBeInTheDocument();
  });

  it("links to the given target", () => {
    renderWithProviders(<BrandMark to="/admin" />);
    expect(
      screen.getByRole("link", { name: "Hasoub Talent Bridge" }),
    ).toHaveAttribute("href", "/admin");
  });

  it("places the mark before the name in right-to-left", async () => {
    await act(() => i18n.changeLanguage("he"));
    const { container } = renderWithProviders(<BrandMark to="/" />);
    expect(document.documentElement.dir).toBe("rtl");
    const name = screen.getByText(i18n.t("app.title"));
    expect(
      mark(container).compareDocumentPosition(name) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });
});
