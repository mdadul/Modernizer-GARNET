import { Navigate, Route, Routes } from 'react-router-dom'

import { AppShell } from '@/app/AppShell'
import { PitchDeck } from '@/pitch/PitchDeck'

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<PitchDeck />} />
      <Route path="/dashboard" element={<AppShell />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
