import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { resetPageCovers, usePageCover } from "~/features/shell/page-cover";
import { useCoverTurn } from "./cover-turn";

/** My Siddur's sheet, as features/siddur/MySiddur.tsx decides it: open by itself only when nothing else covers the page. */
function Siddur({ active }: { active: boolean }) {
  const covered = usePageCover("my-siddur", active);
  return active && covered === false ? <p>siddur</p> : null;
}
function TryLink({ wanted }: { wanted: boolean }) {
  return useCoverTurn("experiment-try-link", wanted) ? <p>try-link</p> : null;
}

afterEach(() => resetPageCovers());

// @feature SHL-102
describe("the try-link sheet and other things that cover the page", () => {
  it("shown when nothing else covers the page, and something that opens later does not open over it", async () => {
    const { rerender } = render(<><TryLink wanted /><Siddur active={false} /></>);
    await act(async () => {});
    expect(screen.getByText("try-link")).toBeTruthy();
    rerender(<><TryLink wanted /><Siddur active /></>);
    await act(async () => {});
    expect(screen.queryByText("siddur")).toBeNull();
  });

  it("waits while something else covers the page, and is shown once it closes", async () => {
    const { rerender } = render(<><Siddur active /><TryLink wanted={false} /></>);
    await act(async () => {});
    expect(screen.getByText("siddur")).toBeTruthy();
    rerender(<><Siddur active /><TryLink wanted /></>);
    await act(async () => {});
    expect(screen.queryByText("try-link")).toBeNull();
    rerender(<><Siddur active={false} /><TryLink wanted /></>);
    await act(async () => {});
    expect(screen.getByText("try-link")).toBeTruthy();
  });

  it("not wanted: not shown, and covers nothing", async () => {
    render(<><TryLink wanted={false} /><Siddur active /></>);
    await act(async () => {});
    expect(screen.queryByText("try-link")).toBeNull();
    expect(screen.getByText("siddur")).toBeTruthy();
  });
});
