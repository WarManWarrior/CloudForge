import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { Toaster, resetToastsForTests, toast } from "./toast";

afterEach(() => {
  resetToastsForTests();
});

describe("CSP-safe toaster", () => {
  it("renders class-based dark markup with no inline styles", () => {
    render(<Toaster />);
    act(() => {
      toast.success("Role verified", { description: "AssumeRole succeeded." });
    });

    const item = screen.getByRole("status");
    expect(item).toHaveClass("toast", "toast-success");
    expect(item).toHaveTextContent("Role verified");
    expect(item).toHaveTextContent("AssumeRole succeeded.");
    expect(item.getAttribute("style")).toBeNull();
  });

  it("marks failures as alerts and dismisses on demand", async () => {
    render(<Toaster />);
    act(() => {
      toast.error("Connection failed", { description: "AccessDenied" });
    });

    const alert = screen.getByRole("alert");
    expect(alert).toHaveClass("toast-error");
    await userEvent.click(screen.getByRole("button", { name: "Dismiss notification" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
