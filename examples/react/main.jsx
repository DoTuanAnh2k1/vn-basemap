import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import VnBasemap from './VnBasemap.jsx'

function App () {
  const [dark, setDark] = useState(false)
  return (
    <>
      <VnBasemap dark={dark} marker={{ lon: 108.2208, lat: 16.0678, text: 'Đà Nẵng' }} />
      <button style={{ position: 'absolute', top: 10, left: 10 }} onClick={() => setDark(!dark)}>
        {dark ? 'Nền sáng' : 'Nền tối'}
      </button>
    </>
  )
}

createRoot(document.getElementById('root')).render(<StrictMode><App /></StrictMode>)
