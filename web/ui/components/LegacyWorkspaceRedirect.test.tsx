import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { LegacyWorkspaceRedirect } from "./LegacyWorkspaceRedirect";

const replace = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));

test("replaces the old URL instead of adding a Back-button loop", () => {
  render(<LegacyWorkspaceRedirect destination="/labs/" />);
  expect(replace).toHaveBeenCalledWith("/labs/");
  expect(screen.getByRole("status")).toHaveTextContent("Opening page");
});
