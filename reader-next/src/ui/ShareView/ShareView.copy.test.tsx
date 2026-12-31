import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ShareView } from "./ShareView";

const url = "https://www.sefaria.org/Genesis.1.1?lang=en&with=all";
const otherUrl = "https://www.sefaria.org/Exodus.3.1?lang=en&with=all";

const saved: [object, string, PropertyDescriptor | undefined][] = [];

/** Replaces one of the browser's copy functions until the test ends. */
function replace(target: object, name: string, value: unknown) {
  saved.push([target, name, Object.getOwnPropertyDescriptor(target, name)]);
  Object.defineProperty(target, name, { value, configurable: true });
}

afterEach(() => {
  for (const [target, name, own] of saved.splice(0).reverse()) {
    if (own) Object.defineProperty(target, name, own);
    else Reflect.deleteProperty(target, name);
  }
});

/** The browser's two ways to copy. `undefined` means the browser does not have that one. */
function browser({ writeText, execCommand }: { writeText?: () => Promise<void>; execCommand?: () => boolean }) {
  replace(navigator, "clipboard", writeText ? { writeText } : undefined);
  replace(document, "execCommand", execCommand);
}

const allowed = () => Promise.resolve();
const refused = () => Promise.reject(new Error("refused"));

/** A clipboard write that ends when the test says so. */
function slowWrite() {
  let resolve!: () => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<void>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { writeText: () => promise, resolve, reject };
}

async function press() {
  await userEvent.click(screen.getByRole("button", { name: "Copy link" }));
  await act(async () => {});
}

const note = () => screen.getByRole("status");
const box = () => screen.getByRole<HTMLInputElement>("textbox", { name: "Shareable link" });

// @feature CON-061
describe("ShareView: the copied note", () => {
  it("appears when the clipboard takes the link", async () => {
    const execCommand = vi.fn(() => false);
    browser({ writeText: allowed, execCommand });
    render(<ShareView url={url} />);
    await press();
    expect(note()).toHaveTextContent("Link copied");
    expect(execCommand).not.toHaveBeenCalled();
  });

  it.each([
    ["refuses", refused],
    ["is missing", undefined],
  ])("appears when the clipboard %s and the older way copies", async (_, writeText) => {
    const execCommand = vi.fn(() => true);
    browser({ writeText, execCommand });
    render(<ShareView url={url} />);
    await press();
    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(note()).toHaveTextContent("Link copied");
  });

  it.each([
    ["returns false", () => false],
    [
      "throws",
      () => {
        throw new Error("not allowed");
      },
    ],
    ["is missing", undefined],
  ])("does not appear when the clipboard refuses and the older way %s; the link stays selected", async (_, execCommand) => {
    browser({ writeText: refused, execCommand });
    render(<ShareView url={url} />);
    await press();
    expect(note()).toBeEmptyDOMElement();
    expect([box().selectionStart, box().selectionEnd]).toEqual([0, url.length]);
  });

  it("goes away when a later copy fails", async () => {
    const writeText = vi.fn(allowed);
    browser({ writeText, execCommand: () => false });
    render(<ShareView url={url} />);
    await press();
    expect(note()).toHaveTextContent("Link copied");
    writeText.mockImplementation(refused);
    box().setSelectionRange(0, 0);
    await press();
    expect(note()).toBeEmptyDOMElement();
    expect([box().selectionStart, box().selectionEnd]).toEqual([0, url.length]);
  });

  it("goes away when the link changes, and the button keeps the focus", async () => {
    browser({ writeText: allowed });
    const { rerender } = render(<ShareView url={url} />);
    await press();
    const button = screen.getByRole("button", { name: "Copy link" });
    act(() => button.focus());
    rerender(<ShareView url={otherUrl} />);
    expect(note()).toBeEmptyDOMElement();
    expect(button).toHaveFocus();
    rerender(<ShareView url={url} />);
    expect(note()).toBeEmptyDOMElement();
  });

  it("does not come back when a copy of the old link ends after the change", async () => {
    const slow = slowWrite();
    browser({ writeText: slow.writeText });
    const { rerender } = render(<ShareView url={url} />);
    await press();
    rerender(<ShareView url={otherUrl} />);
    await act(async () => slow.resolve());
    expect(note()).toBeEmptyDOMElement();
  });

  it("of the new link stays when a copy of the old link fails late", async () => {
    const slow = slowWrite();
    const writeText = vi.fn(allowed).mockImplementationOnce(slow.writeText);
    browser({ writeText, execCommand: () => false });
    const { rerender } = render(<ShareView url={url} />);
    await press();
    rerender(<ShareView url={otherUrl} />);
    await press();
    await act(async () => slow.reject(new Error("refused")));
    expect(note()).toHaveTextContent("Link copied");
  });
});
