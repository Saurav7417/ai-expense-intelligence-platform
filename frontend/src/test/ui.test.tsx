import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ErrorBox, PaceChart, SourceTag } from "../ui";

const tag = (category_source: string, category_confidence: number | null = null, needs_review = false) =>
  render(<SourceTag e={{ category_source, category_confidence, needs_review }} />);

describe("SourceTag: provenance must never be mislabelled", () => {
  it("labels model suggestions as AI with the unmeasured confidence", () => { tag("llm", 0.85); expect(screen.getByText("AI suggested · 85%")).toBeInTheDocument(); });
  it("labels keyword matches as such, not as AI", () => { tag("rules"); expect(screen.getByText("Keyword match")).toBeInTheDocument(); expect(screen.queryByText(/AI/)).toBeNull(); });
  it("labels demo seed data as demo data, never as AI", () => { tag("demo_seed"); expect(screen.getByText("Demo data")).toBeInTheDocument(); expect(screen.queryByText(/AI/)).toBeNull(); });
  it("labels user choices and learned rules", () => { tag("user"); expect(screen.getByText("Set by you")).toBeInTheDocument(); });
  it("learned rule", () => { tag("user_rule"); expect(screen.getByText("Your saved rule")).toBeInTheDocument(); });
  it("needs_review takes priority over the source label", () => { tag("llm", 0.4, true); expect(screen.getByText(/Review/)).toBeInTheDocument(); expect(screen.queryByText(/AI suggested/)).toBeNull(); });
});

describe("PaceChart", () => {
  const money = (n: number) => `₹${n}`;
  it("exposes the numbers to screen readers", () => {
    render(<PaceChart current={[0, 100, 300]} previous={[0, 50, 100, 150]} days={30} todayDay={3} money={money} prevLabel="September 2026" />);
    expect(screen.getByRole("img")).toHaveAttribute("aria-label", expect.stringContaining("This month: ₹300 by day 3"));
    expect(screen.getByRole("img").getAttribute("aria-label")).toContain("September 2026: ₹100 by the same day");
  });
  it("renders without data instead of crashing", () => {
    render(<PaceChart current={[]} previous={[]} days={30} todayDay={null} money={money} prevLabel="Last" />);
    expect(screen.getByRole("img")).toBeInTheDocument();
  });
});

describe("ErrorBox", () => {
  it("offers a retry that calls back", async () => {
    const retry = vi.fn(); render(<ErrorBox msg="Boom" retry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Boom");
    await userEvent.click(screen.getByRole("button", { name: "Try again" })); expect(retry).toHaveBeenCalledOnce();
  });
});
