// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Toaster } from 'react-hot-toast'
import { createBrowserRouter, RouterProvider } from 'react-router-dom' 
import './i18n'
import './index.css'
import Home from './pages/home/Home'
import Entity from './pages/entity/Entity'

// the router which provides the various pages based on URLs
const router = createBrowserRouter([
  {path:"/", element: <Home />},
  {path:"/:type/:id", element: <Entity />}
])

// React entrypoint: mounts the app into the DOM element provided by `index.html`.
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* use the router we defined above to provide the page contents */}
    <RouterProvider router={router}/>
    {/* Global toast container for displaying error notifications */}
    <Toaster
      position="bottom-center"
      toastOptions={{
        duration: 6000,
        error: {
          ariaProps: { role: 'alert', 'aria-live': 'assertive' },
        },
      }}
    />
  </StrictMode>,
)
