import { render, screen } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { beforeEach, describe, expect, it } from "vitest";
import { resetPageCovers, usePageCover } from "./page-cover";

const seen: Record<string, (boolean | null)[]> = {};
function Part({ name, covering }: { name: string; covering: boolean }) {
  const covered = usePageCover(name, covering);
  (seen[name] ??= []).push(covered);
  return <output data-testid={name}>{String(covered)}</output>;
}
beforeEach(() => {
  resetPageCovers();
  for (const k of Object.keys(seen)) delete seen[k];
});

// @feature SHL-098
describe("usePageCover", () => {
  it("unknown (null) on the first render, then known, with what covers the page at mount already counted", () => {
    render(<><Part name="sheet" covering={false} /><Part name="modal" covering /></>);
    expect(seen.sheet).toEqual([null, true]); // never a "false" before the modal had said it covers the page
    expect(screen.getByTestId("sheet")).toHaveTextContent("true");
  });
  it("unknown in the server's render", () => {
    expect(renderToString(<Part name="sheet" covering={false} />)).toContain(">null<");
  });
  it("each is told about the others and not itself", () => {
    const view = render(<><Part name="sheet" covering /><Part name="modal" covering={false} /></>);
    expect(screen.getByTestId("sheet")).toHaveTextContent("false");
    expect(screen.getByTestId("modal")).toHaveTextContent("true");
    view.rerender(<><Part name="sheet" covering={false} /><Part name="modal" covering={false} /></>);
    expect(screen.getByTestId("modal")).toHaveTextContent("false");
  });
  it("a cover that goes away with its component lets go", () => {
    const view = render(<><Part name="sheet" covering={false} /><Part name="modal" covering /></>);
    view.rerender(<Part name="sheet" covering={false} />);
    expect(screen.getByTestId("sheet")).toHaveTextContent("false");
  });
});
