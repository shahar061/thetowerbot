import { expect, test, vi } from "vitest";
import FleetPage from "./page";

const redirect = vi.fn();
vi.mock("next/navigation", () => ({ redirect: (path: string) => redirect(path) }));

test("the old Fleet entry opens the default overview", () => {
  FleetPage();
  expect(redirect).toHaveBeenCalledWith("/");
});
