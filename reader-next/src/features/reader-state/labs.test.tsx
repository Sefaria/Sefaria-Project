import { describe, expect, it } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { viewerQuery } from "~/features/auth/viewer";
import type { Viewer } from "~/lib/auth/session";
import { useLab } from "./labs";

const reader: Viewer = { id: 1, name: "Reader One", isStaff: false };

function Probe() {
  return <span data-testid="social">{useLab("social") ? "on" : "off"}</span>;
}

function mount(qc: QueryClient) {
  return render(
    <QueryClientProvider client={qc}>
      <Probe />
    </QueryClientProvider>,
  );
}

// @feature SHL-076 Social lab and /social routes
describe("useLab: Social for every signed-in reader", () => {
  it("is off for a signed-out reader with no opt-in, and turns on as soon as someone is signed in (staff or not)", () => {
    const qc = new QueryClient();
    qc.setQueryData(["remote-config"], {});
    mount(qc);
    expect(screen.getByTestId("social").textContent).toBe("off");
    act(() => void qc.setQueryData(viewerQuery.queryKey, reader));
    expect(screen.getByTestId("social").textContent).toBe("on");
  });

  it("stays off for a signed-in reader while remote config switches the lab off", () => {
    const qc = new QueryClient();
    qc.setQueryData(["remote-config"], { "feature.reader.labs.social": false });
    qc.setQueryData(viewerQuery.queryKey, reader);
    mount(qc);
    expect(screen.getByTestId("social").textContent).toBe("off");
  });
});
