import assert from 'node:assert/strict'
import { beforeEach, describe, test, vi } from 'vitest'

import {
  categoryStatusCounts,
  bucketByRelevance,
  countByStatus,
  groupChecksByCategory,
  normalizeGeoCategory,
  sortChecks,
  statusStyles,
} from './geoActionablesShared.js'
import { blogUrlForGeoCheck, effortMetaForCheck } from './geoAccionableEffort.js'
import {
  cleanGoogleSerp,
  localizedActionableTitle,
  localizeActionableText,
  priorityBand,
  priorityLabel,
  priorityTone,
  titleFromCustomSource,
  translateEsToEnBasic,
} from './geoActionableI18n.js'
import {
  fortnightDisplayIndex,
  fortnightEstimatedRange,
  fortnightGlobalIndex,
  fortnightWeekLabel,
  playbookCheckTitle,
  playbookContentTitle,
  playbookExtraTitle,
  playbookFortnightTitle,
  playbookMonthFocus,
  playbookMonthTitle,
  sanitizePlaybookCopy,
  stripContentChannelSuffix,
} from './geoPlaybookLabels.js'
import {
  CRECE_PLAYBOOK_SCAN_UPDATED_KEY,
  completedFortnightsBefore,
  computeFortnightProgressLive,
  computeMonthProgressLive,
  consumePlaybookScanUpdated,
  findFortnightById,
  markPlaybookScanUpdated,
  orderedFortnights,
  playbookTaskAnchorId,
  resolveLearnForContentItem,
  resolveLearnForExtra,
  resolveLearnForGeoCategory,
} from './geoPlaybookUtils.js'

function storage() {
  const values = new Map()
  return {
    getItem: (key) => values.get(key) ?? null,
    removeItem: (key) => values.delete(key),
    setItem: (key, value) => values.set(key, String(value)),
  }
}

beforeEach(() => {
  vi.stubGlobal('sessionStorage', storage())
})

describe('GEO actionable grouping and labels', () => {
  const checks = [
    { id: 'speed', category: 'technical', status: 'fail', relevance: 95 },
    { id: 'reddit', category: 'off_page', status: 'warn', relevance: 75 },
    { id: 'schema', category: 'content', status: 'pass', relevance: 75 },
    { id: 'mystery', category: null, status: 'unknown', relevance: 'bad' },
  ]

  test('counts, sorts, buckets, and groups an audit action list', () => {
    assert.deepEqual(countByStatus(checks), { pass: 1, warn: 1, fail: 1, unknown: 1 })
    assert.deepEqual(sortChecks(checks).map((c) => c.id), ['speed', 'reddit', 'schema', 'mystery'])
    const buckets = bucketByRelevance(checks)
    assert.deepEqual(buckets.high.map((c) => c.id), ['speed'])
    assert.deepEqual(buckets.mid.map((c) => c.id), ['reddit', 'schema'])
    assert.deepEqual(buckets.low.map((c) => c.id), ['mystery'])

    const grouped = groupChecksByCategory(checks)
    assert.deepEqual(grouped.technical.map((c) => c.id), ['speed'])
    assert.deepEqual(grouped.other.map((c) => c.id), ['mystery'])
    assert.deepEqual(categoryStatusCounts(checks), {
      pass: 1,
      warn: 1,
      fail: 1,
      unknown: 1,
      total: 4,
    })
  })

  test('normalizes categories and supplies every status treatment', () => {
    assert.equal(normalizeGeoCategory(' OFF_PAGE '), 'off_page')
    assert.equal(normalizeGeoCategory('sales'), 'other')
    for (const status of ['pass', 'warn', 'fail', 'unknown', 'unexpected']) {
      assert.match(statusStyles(status), /border/)
    }
  })

  test('maps effort metadata and builds safe blog searches', () => {
    const t = (key) => `translated:${key}`
    assert.deepEqual(effortMetaForCheck({ id: 'src_geo_forbes' }, t), {
      time: 'translated:geoAccionables.effort.source.time',
      difficulty: 'translated:geoAccionables.effort.source.difficulty',
    })
    assert.match(effortMetaForCheck({ id: 'site_speed' }, t).time, /override\.site_speed/)
    assert.match(effortMetaForCheck({ category: 'off_page' }, t).time, /off_page/)
    assert.match(effortMetaForCheck({ category: 'other' }, t).time, /technical/)
    assert.equal(
      blogUrlForGeoCheck({ title: 'Mejorar schema & citabilidad' }),
      'https://crecerank.com/blog/?s=Mejorar%20schema%20%26%20citabilidad',
    )
  })
})

describe('GEO localization', () => {
  test('cleans SERP labels and translates common backend findings', () => {
    assert.equal(cleanGoogleSerp('Marca en Reddit (Google SERP)  '), 'Marca en Reddit')
    assert.equal(
      translateEsToEnBasic('No detectamos JSON-LD en la home.'),
      'No JSON-LD detected on the homepage.',
    )
    assert.equal(localizeActionableText('Archivo robots.txt (Google SERP)', false), 'Archivo robots.txt')
    assert.equal(
      localizeActionableText('Robots.txt accesible y con reglas User-agent.', true),
      'robots.txt is reachable and has User-agent rules.',
    )
  })

  test('derives recognizable custom-source names across domain types', () => {
    assert.equal(
      titleFromCustomSource(
        { primary_url: 'https://www.clutch.co/ar/agencies', title: 'Listado relevante' },
        true,
      ),
      'Get listed on Clutch',
    )
    assert.equal(
      titleFromCustomSource({ primary_url: 'news.example.com', title: 'Mención editorial' }),
      'Conseguir mención en Example',
    )
    assert.equal(titleFromCustomSource({ title: 'Marca en LinkedIn (Google SERP)' }, false), 'Marca en LinkedIn')
  })

  test('localizes known, source, phrase, and fallback actionable titles', () => {
    assert.equal(localizedActionableTitle({ id: 'site_speed' }, true), 'Site speed (Lighthouse performance)')
    assert.equal(
      localizedActionableTitle({ id: 'src_geo_forbes', title: 'Artículo: Forbes' }, true),
      'Article: Forbes',
    )
    assert.equal(localizedActionableTitle({ id: 'src_geo_forbes' }, true), 'Outreach to a cited source')
    assert.equal(localizedActionableTitle({ title: 'Archivo robots.txt' }, true), 'robots.txt file')
    assert.equal(localizedActionableTitle({ title: 'Título propio' }, false), 'Título propio')
  })

  test('assigns user-facing priority bands at boundaries', () => {
    assert.equal(priorityBand(85), 'high')
    assert.equal(priorityBand(60), 'mid')
    assert.equal(priorityBand('bad'), 'low')
    assert.equal(priorityLabel(90, true), 'High')
    assert.equal(priorityLabel(70), 'Media')
    assert.equal(priorityLabel(10, true), 'Low')
    assert.deepEqual(priorityTone(90).band, 'high')
    assert.deepEqual(priorityTone(70).band, 'mid')
    assert.deepEqual(priorityTone(10).band, 'low')
  })
})

describe('playbook copy and calendar labels', () => {
  test('sanitizes internal search evidence from client-facing copy', () => {
    assert.equal(
      stripContentChannelSuffix('Crear video — YouTube (semana 2)'),
      'Crear video',
    )
    assert.equal(stripContentChannelSuffix(''), '')
    assert.equal(
      sanitizePlaybookCopy('Idea útil. Búsqueda: site:reddit.com "CreceRank" after:2026-01-01'),
      'Idea útil.',
    )
    assert.equal(sanitizePlaybookCopy('site:reddit.com'), '')
  })

  test('localizes month, fortnight, and check titles with fallbacks', () => {
    assert.equal(playbookMonthTitle({ month: 1, title: 'Fundamentos GEO' }, true), 'GEO foundations')
    assert.equal(playbookMonthTitle({ title: 'Fundamentos GEO' }, true), 'GEO foundations')
    assert.equal(playbookMonthTitle({ title: 'Texto propio' }), 'Texto propio')
    assert.match(playbookMonthFocus({ month: 2 }, true), /Reddit/)
    assert.equal(
      playbookFortnightTitle({ fortnight_id: 'm3_q1', title: 'Video y FAQ' }, true),
      'Video and FAQ',
    )
    assert.equal(playbookCheckTitle({ id: 'schema_markup' }, true), 'Add schema markup (JSON-LD)')
    assert.equal(
      playbookCheckTitle({ id: 'src_geo_forbes', playbook_title: 'Conseguir mención en Forbes' }, true),
      'Get mentioned on Forbes',
    )
    assert.equal(playbookCheckTitle({ id: 'src_geo_unknown' }), 'Conseguir mención en fuente citada')
  })

  test('normalizes content titles for each publication channel', () => {
    assert.equal(playbookContentTitle({ channel: 'reddit' }, true), 'Participate on Reddit')
    assert.equal(
      playbookContentTitle({ channel: 'youtube', title: 'Título recomendado: Cómo medir GEO' }, true),
      'Create YouTube video: Cómo medir GEO',
    )
    assert.equal(playbookContentTitle({ channel: 'youtube', title: 'Crear video en YouTube' }), 'Crear video en YouTube')
    assert.equal(playbookContentTitle({ playbook_slot: 'linkedin_article' }), 'Publicar artículo en LinkedIn')
    assert.equal(playbookContentTitle({ channel: 'gmb' }, true), 'Post on Google Business')
    assert.equal(playbookContentTitle({ channel: 'social_media' }), 'Publicar carrusel en redes')
    assert.equal(
      playbookContentTitle({ playbook_title: 'Ingresar en listado de Clutch' }, true),
      'Get listed on Clutch',
    )
    assert.equal(playbookContentTitle({}, true), 'Suggested content')
    assert.equal(playbookExtraTitle({ task_type: 'linkedin_article' }, true), 'Publish a LinkedIn article')
  })

  test('computes fortnight indices, week labels, and date ranges', () => {
    assert.equal(fortnightDisplayIndex({ index: 2 }), 2)
    assert.equal(fortnightDisplayIndex({ fortnight_id: 'm4_q2' }), 2)
    assert.equal(fortnightDisplayIndex({}), 1)
    assert.equal(fortnightGlobalIndex({ fortnight_id: 'm3_q2' }), 6)
    assert.equal(fortnightGlobalIndex({ month: 2, index: 1 }), 3)
    assert.equal(fortnightWeekLabel({ fortnight_id: 'm2_q1' }, true), 'Week 5 and 6')
    assert.equal(fortnightEstimatedRange({}, null), '')
    assert.equal(fortnightEstimatedRange({}, 'not-a-date'), '')
    assert.match(
      fortnightEstimatedRange({ fortnight_id: 'm1_q1' }, '2026-01-01T12:00:00Z', 'en-US'),
      /Jan/,
    )
    assert.match(
      fortnightEstimatedRange({ fortnight_id: 'm1_q1' }, '2026-12-25T12:00:00Z', 'en-US'),
      /2027/,
    )
  })
})

describe('live playbook progress and lookup', () => {
  const fortnight = {
    fortnight_id: 'm1_q1',
    geo_sections: [
      {
        key: 'technical',
        items: [
          { id: 'robots', status: 'pass' },
          { id: 'schema', status: 'fail' },
        ],
      },
      {
        key: 'custom_mentions',
        items: [{ id: 'forbes', status: 'warn' }],
      },
    ],
    content_integrated: {
      reddit: [{ playbook_task_id: 'reddit-1' }],
      youtube: [{ playbook_task_id: 'youtube-1' }, {}],
      extras: [{ id: 'extra-1' }, {}],
    },
  }

  test('combines audit checks, content tasks, and manual overrides', () => {
    assert.deepEqual(
      computeFortnightProgressLive(fortnight, {
        schema: true,
        forbes: true,
        'reddit-1': true,
        'extra-1': false,
      }),
      { done: 4, total: 6, pending: 2 },
    )
    const month = {
      fortnights: [fortnight, { ...fortnight, fortnight_id: 'm1_q2', blurred: true }],
    }
    assert.deepEqual(computeMonthProgressLive(month, {}, { excludeBlurred: true }), {
      done: 1,
      total: 6,
      pending: 5,
    })
  })

  test('marks a new scan once and safely consumes the signal', () => {
    markPlaybookScanUpdated()
    assert.ok(sessionStorage.getItem(CRECE_PLAYBOOK_SCAN_UPDATED_KEY))
    assert.equal(consumePlaybookScanUpdated(), true)
    assert.equal(consumePlaybookScanUpdated(), false)
  })

  test('resolves help content by category, slot, and explicit overrides', () => {
    const learn = {
      technical: { href: '/technical' },
      mention: { href: '/mentions' },
      reddit_comment: { href: '/reddit' },
      youtube: { href: '/youtube' },
      linkedin_article: { href: '/linkedin' },
      gmb_post: { href: '/gmb' },
      social_carousel: { href: '/social' },
    }
    assert.deepEqual(resolveLearnForGeoCategory('technical', learn), learn.technical)
    assert.deepEqual(resolveLearnForGeoCategory('content', learn), learn.mention)
    assert.deepEqual(resolveLearnForContentItem({ learn: { href: '/custom' } }, '', learn), { href: '/custom' })
    assert.deepEqual(resolveLearnForContentItem({ playbook_slot: 'reddit_comment' }, '', learn), learn.reddit_comment)
    assert.deepEqual(resolveLearnForContentItem({}, 'youtube', learn), learn.youtube)
    assert.deepEqual(resolveLearnForContentItem({}, 'linkedin', learn), learn.linkedin_article)
    assert.deepEqual(resolveLearnForContentItem({}, 'gmb', learn), learn.gmb_post)
    assert.deepEqual(resolveLearnForContentItem({}, 'social_media', learn), learn.social_carousel)
    assert.equal(resolveLearnForContentItem({}, 'unknown', learn), null)
    assert.deepEqual(resolveLearnForExtra({ task_type: 'linkedin_article' }, learn), learn.linkedin_article)
    assert.equal(resolveLearnForExtra({ task_type: 'other' }, learn), null)
  })

  test('finds, orders, and identifies completed earlier fortnights', () => {
    const done = { a: true }
    const months = [
      {
        month: 1,
        fortnights: [
          {
            fortnight_id: 'm1_q1',
            geo_sections: [{ items: [{ id: 'a', status: 'fail' }] }],
          },
          { fortnight_id: 'm1_q2', locked: true, geo_sections: [] },
        ],
      },
      { month: 2, fortnights: [{ fortnight_id: 'm2_q1', geo_sections: [] }] },
    ]
    assert.equal(orderedFortnights(months).length, 3)
    assert.equal(findFortnightById(months, 'm1_q2').month.month, 1)
    assert.equal(findFortnightById(months, 'missing'), null)
    assert.deepEqual(
      completedFortnightsBefore(months, 'm2_q1', done).map((x) => x.fortnight.fortnight_id),
      ['m1_q1'],
    )
    assert.deepEqual(completedFortnightsBefore(months, 'm1_q1', done), [])
    assert.equal(playbookTaskAnchorId('source:forbes/es'), 'playbook-task-source_forbes_es')
  })
})
