import { appendPromptsToScan, getBrand } from '../../api.js'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../../constants/promptLimits.js'
import { getWebMcpDeps } from '../depsStore.js'
import { registerWebMcpTool } from '../registry.js'

function parsePromptLines(text) {
  return String(text || '')
    .split(/\r?\n/)
    .map((s) => s.trim().slice(0, ANALYSIS_PROMPT_MAX_LEN))
    .filter(Boolean)
}

export function registerAppendPromptsTool() {
  return registerWebMcpTool({
    name: 'crecerank_append_prompts',
    description:
      'Agrega uno o más prompts al último análisis completado de la marca activa (misma lógica que el modal en /prompts). Un prompt por línea.',
    inputSchema: {
      type: 'object',
      properties: {
        prompts_text: {
          type: 'string',
          description: 'Prompts separados por líneas (10–300 caracteres cada uno)',
        },
        prompts: {
          type: 'array',
          items: { type: 'string' },
          description: 'Alternativa: lista de strings',
        },
      },
    },
    execute: async (input) => {
      const args = input && typeof input === 'object' ? input : {}
      if (!getWebMcpDeps().getUser()) return 'Error: iniciá sesión primero.'

      let lines = []
      if (Array.isArray(args.prompts)) {
        lines = args.prompts.map((p) => String(p).trim()).filter(Boolean)
      } else if (args.prompts_text) {
        lines = parsePromptLines(args.prompts_text)
      }

      if (!lines.length) return 'Error: indicá al menos un prompt.'

      for (let i = 0; i < lines.length; i++) {
        const tx = lines[i]
        if (tx.length < ANALYSIS_PROMPT_MIN_LEN || tx.length > ANALYSIS_PROMPT_MAX_LEN) {
          return `Error: prompt ${i + 1} debe tener entre ${ANALYSIS_PROMPT_MIN_LEN} y ${ANALYSIS_PROMPT_MAX_LEN} caracteres.`
        }
      }

      const brand = await getBrand()
      if (!brand?.brand_id) return 'Error: no hay marca activa.'

      try {
        const res = await appendPromptsToScan(lines)
        return JSON.stringify(
          {
            ok: true,
            brand_id: brand.brand_id,
            prompts_added: lines.length,
            detail: res,
          },
          null,
          2,
        )
      } catch (e) {
        return `Error: ${e?.message || String(e)}`
      }
    },
  })
}
