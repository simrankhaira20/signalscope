import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { FilterProvider } from "./context/FilterContext";
import Overview from "./pages/Overview";
import TrendExplorer from "./pages/TrendExplorer";
import EntityExplorer from "./pages/EntityExplorer";
import SignalExplorer from "./pages/SignalExplorer";
import DataOperations from "./pages/DataOperations";

function App() {
  return (
    <FilterProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Overview />} />
            <Route path="trends" element={<TrendExplorer />} />
            <Route path="entities" element={<EntityExplorer />} />
            <Route path="entities/:entityId" element={<EntityExplorer />} />
            <Route path="signals" element={<SignalExplorer />} />
            <Route path="operations" element={<DataOperations />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </FilterProvider>
  );
}

export default App;
