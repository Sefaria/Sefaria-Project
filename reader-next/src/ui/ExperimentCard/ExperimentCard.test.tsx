// @feature SHL-099 Reader experiments: the leaderboard and votes
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { ExperimentStatsLine } from "./ExperimentCard";

describe("ExperimentStatsLine", () => {
  it("came back as a share of those who tried; hidden counts left out", () => {
    render(<ExperimentStatsLine tried={1200} cameBackShare={0.254} votes={null} />);
    expect(screen.getByTestId("experiment-stats")).toHaveTextContent("Tried by 1,200 · 25% came back");
  });
  it("every count hidden: New in their place, unless the card's chip already says it", () => {
    const { rerender } = render(<ExperimentStatsLine tried={null} cameBackShare={null} votes={null} />);
    expect(screen.getByTestId("experiment-stats")).toHaveTextContent(/^New$/);
    rerender(<ExperimentStatsLine tried={null} cameBackShare={null} votes={null} sayNew={false} />);
    expect(screen.queryByTestId("experiment-stats")).toBeNull();
  });
  it("staff see up and down, whatever their size", () => {
    render(<ExperimentStatsLine tried={null} cameBackShare={null} votes={null} up={2} down={0} />);
    expect(screen.getByTestId("experiment-stats")).toHaveTextContent("New · Staff: 2 up, 0 down");
  });
  it("Hebrew", () => {
    render(
      <InterfaceLangProvider lang="hebrew">
        <ExperimentStatsLine tried={40} cameBackShare={0.5} votes={12} />
      </InterfaceLangProvider>,
    );
    expect(screen.getByTestId("experiment-stats")).toHaveTextContent("נוסה על ידי 40 · 50% חזרו · 12 הצבעות");
  });
});
