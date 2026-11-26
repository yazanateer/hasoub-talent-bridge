import { Route, Routes, useLocation } from "react-router";

/** Shows where a test landed and the router state it carried. */
export function Landed() {
  const location = useLocation();
  return (
    <div data-testid="landed">
      {location.pathname}
      {location.state ? ` ${JSON.stringify(location.state)}` : ""}
    </div>
  );
}

/** The page under test at `path`, and a marker on every other route. */
export function WithLandings({
  path,
  page,
}: {
  path: string;
  page: React.ReactElement;
}) {
  return (
    <Routes>
      <Route path={path} element={page} />
      <Route path="*" element={<Landed />} />
    </Routes>
  );
}
