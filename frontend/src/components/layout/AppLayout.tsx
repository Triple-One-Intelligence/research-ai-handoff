// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { Outlet } from "react-router-dom";
import { DemoBanner } from "../common/DemoBanner";
import "./AppLayout.css";

/** Root layout shell; pages place the copyright footer in their own main column. */
export function AppLayout() {
  return (
    <div className="app-layout">
      <DemoBanner />
      <Outlet />
    </div>
  );
}
