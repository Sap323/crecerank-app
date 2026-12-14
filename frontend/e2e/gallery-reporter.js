import { writeGalleryIndex, upsertManifest, ensureRunId } from './gallery.js'

class GalleryReporter {
  onBegin() {
    const runId = ensureRunId()
    upsertManifest({
      id: runId,
      startedAt: new Date().toISOString(),
      baseURL: process.env.E2E_BASE_URL || '',
      status: 'running',
    })
  }

  onEnd(result) {
    const failed = (result?.status || '') === 'failed' || (result?.status || '') === 'timedout'
    upsertManifest({
      id: ensureRunId(),
      finishedAt: new Date().toISOString(),
      status: failed ? 'failed' : 'passed',
    })
    const htmlPath = writeGalleryIndex()
    console.log(`E2E screenshot gallery: ${htmlPath}`)
  }
}

export default GalleryReporter
