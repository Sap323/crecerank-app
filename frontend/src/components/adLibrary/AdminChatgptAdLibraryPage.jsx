import { useSearchParams } from 'react-router-dom'
import CaptureView from './CaptureView.jsx'
import ChromeCaptureView from './ChromeCaptureView.jsx'
import LibraryView from './LibraryView.jsx'

const SECTIONS = {
  library: 'library',
  captures: 'captures',
  capturesV2: 'captures-v2',
  capturesChrome: 'captures-chrome',
}

export default function AdminChatgptAdLibraryPage() {
  const [params, setParams] = useSearchParams()
  const raw = params.get('section')
  const section = raw === SECTIONS.capturesChrome
    ? SECTIONS.capturesChrome
    : raw === SECTIONS.capturesV2
      ? SECTIONS.capturesV2
      : raw === SECTIONS.captures
        ? SECTIONS.captures
        : SECTIONS.library

  const selectSection = (nextSection) => {
    const next = new URLSearchParams(params)
    if (nextSection === SECTIONS.library) next.delete('section')
    else next.set('section', nextSection)
    setParams(next)
  }

  const tabClass = (id) =>
    `rounded-lg px-3 py-2 text-sm font-semibold ${section === id ? 'bg-white shadow-sm dark:bg-zinc-950' : 'text-crece-muted'}`

  return (
    <div className="space-y-5">
      <div className="flex w-fit flex-wrap gap-1 rounded-xl bg-gray-100 p-1 dark:bg-zinc-800">
        <button type="button" onClick={() => selectSection(SECTIONS.library)} className={tabClass(SECTIONS.library)}>
          Biblioteca
        </button>
        <button type="button" onClick={() => selectSection(SECTIONS.captures)} className={tabClass(SECTIONS.captures)}>
          Capturas
        </button>
        <button type="button" onClick={() => selectSection(SECTIONS.capturesV2)} className={tabClass(SECTIONS.capturesV2)}>
          Captura v2
        </button>
        <button type="button" onClick={() => selectSection(SECTIONS.capturesChrome)} className={tabClass(SECTIONS.capturesChrome)}>
          Chrome
        </button>
      </div>
      {section === SECTIONS.captures ? (
        <CaptureView engine="cloro" />
      ) : section === SECTIONS.capturesV2 ? (
        <CaptureView engine="dataforseo" />
      ) : section === SECTIONS.capturesChrome ? (
        <ChromeCaptureView />
      ) : (
        <LibraryView />
      )}
    </div>
  )
}
