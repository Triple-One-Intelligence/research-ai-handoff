// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Toaster } from 'react-hot-toast'
import { createBrowserRouter, RouterProvider } from 'react-router-dom' 
import '@fontsource/merriweather/400.css'
import '@fontsource/merriweather/700.css'
import '@fontsource/open-sans/400.css'
import '@fontsource/open-sans/500.css'
import '@fontsource/open-sans/600.css'
import '@fontsource/open-sans/700.css'
import './i18n'
import './index.css'
import './components/common/Button.css'
import Home from './pages/home/Home'
import Entity from './pages/entity/Entity'
import DocumentationPage from './pages/documentation/DocumentationPage'
import { AppLayout } from './components/layout/AppLayout'
import NotFound from './pages/not-found/NotFound'
import { pruneExpired } from './services/llmTurnCache'

// the router which provides the various pages based on URLs
const router = createBrowserRouter([
  {
    element: <AppLayout />,
    children: [
      { path: '/', element: <Home /> },
      { path: '/docs', element: <DocumentationPage /> },
      { path: '/:type/:id', element: <Entity /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])

const scheduleCachePrune = () => {
  const runPrune = () => {
    void pruneExpired().catch((error) => {
      console.warn('Failed to prune cached AI turns.', error);
    });
  };

  const browserWindow = globalThis as Window & typeof globalThis;
  if (typeof browserWindow.requestIdleCallback === 'function') {
    const idleRunner = browserWindow.requestIdleCallback as (callback: () => void, options?: { timeout: number }) => number;
    idleRunner(runPrune, { timeout: 2000 });
    return;
  }

  browserWindow.setTimeout(runPrune, 300);
};

scheduleCachePrune();

// React entrypoint: mounts the app into the DOM element provided by `index.html`.
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* use the router we defined above to provide the page contents */}
    <RouterProvider router={router}/>
    {/* Global toast container for displaying error notifications */}
    <Toaster
      position="bottom-center"
      containerClassName="app-toast-container"
      toastOptions={{
        duration: 6000,
        error: {
          ariaProps: { role: 'alert', 'aria-live': 'assertive' },
        },
      }}
    />
  </StrictMode>,
)
