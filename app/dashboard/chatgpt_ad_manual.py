"""Ads de ChatGPT pegados a mano cuando la extensión no pudo recuperarlos."""
from __future__ import annotations

import base64
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.dashboard.chatgpt_ad_library import AdIngestContext, ingest_cloro_ads

logger = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parents[2]
IMAGES_DIR = _ROOT / "data" / "manual-chatgpt-ads"

MANUAL_CHATGPT_ADS: tuple[Dict[str, Any], ...] = (
    {
        "id": "manual-es-check24-alquiler-044",
        "country_iso": "ES",
        "prompt_text": "alquiler de coche barato en España",
        "brand_name": "CHECK24 Alquiler de Coches",
        "title": "Alquila Coche desde 0,44€/día",
        "body": "Compara y Alquila tu Coche con Garantía de Mejor Precio.",
        "dest_url": (
            "https://alquiler-coches.check24.es/ul/alquilerdecoches/comparar"
            "?wpset=openai_rc_es"
            "&oppref=gAAAAABqlaoce4SShnZzb1QSCVrwJNy00cNIsbqUCg5WHq5Eu5Y_tuvebueBPt6jq6h_xhZuQdd6dn5tQtndiWo91_IB_FbVbVhHBjQzWBxUq6SHCwueLkgw"
            "&olref=gAAAAABqlaocbfP_GrqKycr6lVgBLjHijMvhC-JSjwNLo2wRkBnOXURrCvwxVujcPT5gBB4NRoUbt02OccsDapK_YZOlB2QLL04j1LkJwGHBZa9PelFeONLimCmmTnZZ1sP_n_SDQEheIam89Byfb0UXpjh3Yji49ww"
        ),
        "image_file": "check24-alquiler-es.png",
    },
    {
        "id": "manual-es-check24-madrid-50",
        "country_iso": "ES",
        "prompt_text": "alquiler de coches en Madrid",
        "brand_name": "CHECK24 Alquiler de Coches",
        "title": "Alquiler de Coches en Madrid",
        "body": "Reserva tu Coche en 2 Minutos y Ahorra más del 50%.",
        "dest_url": (
            "https://alquiler-coches.check24.es/ul/alquilerdecoches/espana/alquilerdecoches-madrid/comparar"
            "?wpset=openai_rc_es"
            "&oppref=gAAAAABqlamSxKKyc6Y0TOheRWbp4V489oh6UD-CpFnaUF5b-rr5vmV7HigkcVpA7NlIcYTScxRi3RqW1AqlbR1pXExehYxtnawWvPhleDRMRHsroxFiXjsw"
            "&olref=gAAAAABqlamS5mvDQGU6WUrfUjlehOx2jgqj2rdzBjBjL2brGx_AJXTXzT0jhzgBUqQp5YVdinTOe2n5H25XvijavQOsU4UkJXTkNEl6LZMlp8f8ageRZueXLxNxL1GEDBzOX1WcN0_1_KysiHgubLi6LmEX-3HbOQw"
        ),
        "image_file": "check24-madrid-50.png",
    },
    {
        "id": "manual-es-check24-madrid-096",
        "country_iso": "ES",
        "prompt_text": "alquiler de coche barato en Madrid",
        "brand_name": "CHECK24 Alquiler de Coches",
        "title": "Alquila Coche desde 0,96€/día",
        "body": "Alquila tu Coche en Madrid con Garantía de Mejor Precio.",
        "dest_url": (
            "https://alquiler-coches.check24.es/ul/alquilerdecoches/espana/alquilerdecoches-madrid/comparar"
            "?wpset=openai_rc_es"
            "&oppref=gAAAAABqlajZ8b7qQoAg0wWon8ikzo0WTuSDGEiKtCZ2HdWNoKNbIX8ZgS4FMFsrTZOhxDg9XVAu3xcBPPMsIJtiL0qrfQ5-FXhSGrkZLoJBHFuGkupK-KYw"
            "&olref=gAAAAABqlajZgihHbXIb9qAHBS8GRw0_fD6YlLEom2l7AfFNOyTXd4ai2c-uLMh9Zs0liF0uHBLWrBzkrz8xtKUsfCuu_9CIjH0HYHFz3-p3cGub0im51C9mcW95K1y5fjDmOpkDnJB-SjMwdlpUZMoaiw9gfxZjbww"
        ),
        "image_file": "check24-madrid-096.png",
    },
    {
        "id": "manual-es-compramostucoche-tasa",
        "country_iso": "ES",
        "prompt_text": "tasar mi coche para venderlo",
        "brand_name": "Compramos tu coche",
        "title": "Tasa tu coche en 3 minutos",
        "body": "Reserva una cita en una de nuestras 110 sucursales.",
        "dest_url": (
            "https://www.compramostucoche.es/valorar/10-1/"
            "?MID=ES_GPT_1000_1_11_0_0_2"
            "&utm_source=GPT&utm_medium=NonBrand"
            "&utm_campaign=ES_GPT_1000_1_11_0_0_0"
            "&utm_content=2"
        ),
        "image_file": "compramostucoche-tasa.png",
    },
    {
        "id": "manual-es-endesa-luz-01090",
        "country_iso": "ES",
        "prompt_text": "contratar luz al mejor precio",
        "brand_name": "ENDESA",
        "title": "Luz al mejor precio",
        "body": "Contrata la Luz a 0,1090€/kWh las 24h durante todo el año.",
        "dest_url": (
            "https://www.endesatarifasluzygas.com/luz"
            "?chat-gpt-ads=openai-ads:prd:chat-gpt-ads:eees:cap:eng:chat-gpt-ads:cpc:pf:pr:cr:luz:ctp:luz:eng:contratar-online:txt:txt:na:na:landing:mtd:na:na:luz:context"
            "&oppref=gAAAAABqlaYsIyz7Y_n6EBvER-K4xfrPIF5pviL-MHRswYft6RPEgdC0WAhACoO83fU6ODDBgow3R8twGEAZrZabwu0JNbKio5wjAsFfxarXBoiL7zLsNKww"
            "&olref=gAAAAABqlaYsvsSgtflLNqsNowR8ikI7VJ39hYfnW1j7-cWMhJow-aV4VluQBcsIwzIPOCwdAwJ6RpkKFh1gEMkH8OF9oMvTfO-kfYBfY1v-13FtIBwLcujuXtlksWFZ4h8_zKDtZBOW99JKprnS-uWjgKBK-aw5Kww"
        ),
        "image_file": "endesa-luz.png",
    },
    {
        "id": "manual-es-guork-latam-70",
        "country_iso": "ES",
        "prompt_text": "contratar talento remoto LATAM",
        "brand_name": "Guork Ventures, LLC",
        "title": "Contrata talento LATAM y ahorra 70%",
        "body": "Talento remoto de LATAM para tu empresa. Ahorra hasta un 70%.",
        "dest_url": (
            "https://guork.es/"
            "?campaign_id=cmpn_6a957c55d95881a28741a15298826cb4"
            "&ad_group_id=adgrp_ef19bd15cfe081a2a791c8b139b552a3"
            "&ad_id=ad_6a957c5a0070819196f345e1a8a8dea5"
            "&oppref=gAAAAABqlaVbkDN_WUXy2Ui3CAkLp1rmYYIguy0lnRBm8E4og-GsvQDPFBJY-ltbew49Y1jCX_H7JBGjhfFEx603spIIhCeIiWnoTsx1nX5dZY6EejKwkGww"
            "&olref=gAAAAABqlaVbwBbOaHTu5WYp65Y3zAYDSBXkhITOLhRTFvYxq-tlv0MjTEgT4pIs5e2SBr_khlIJNemkUvAwZG-rxMLaCaRM6SH90xgr_R7xwjSMIWyEF2KaifVJeG--pdL4pZB_q3KGx2h4GPuVVuUv4rGlWMGOgAw"
        ),
        "image_file": "guork-latam.png",
    },
    {
        "id": "manual-es-movavi-video-editor",
        "country_iso": "ES",
        "prompt_text": "editor de vídeo fácil para PC",
        "brand_name": "Movavi Software Inc",
        "title": "Editor de vídeo fácil para PC",
        "body": "Edita vídeos completos desde el primer día. ¡7 días gratis!",
        "dest_url": (
            "https://www.movavi.com/es/adv/video-editor-trial/"
            "?utm_source=openai&utm_medium=cpc"
            "&utm_campaign=Video+Editor+-+Spain+%28loc-es%29+-+OpenAI+-+Normatov+-+trials"
            "&utm_campaignid=campID&utm_adgroupid=adgroupID"
            "&oppref=gAAAAABqlaTxYQXDoB0fj4Vx4sDOjO8qOK47IjG9hvp1D14kx-w8ECx_id20n_DDawRIeKqdY-nG4igs6I4UK4aVukbmrN1-LaIB_4s26cex0ShgG65io0Iw"
            "&olref=gAAAAABqlaTxpm_NfqjdbAUYLPW2f4GWyPqX68BCoxrhacQHQW0fmzr-SxjGxyTQAbh8WVB7CIYkPQI06hjQ5cZavGcc5-e-V601a83g3TG3HzFDntVbLHjEvJidUqzKyEMCR_o0dbKyL-sAk5zft_jTD26Z_RZk3ww"
        ),
        "image_file": "movavi-video.png",
    },
    {
        "id": "manual-es-sent-api",
        "country_iso": "ES",
        "prompt_text": "API de mensajería para todos los canales",
        "brand_name": "Sent, Inc.",
        "title": "One API. Every channel.",
        "body": "One API for all messaging channels.",
        "dest_url": (
            "https://www.sent.dm/en"
            "?oppref=gAAAAABqlaO74l8rZTFJb81gAvAawXUlM_vzHFt2i2Ki9p7QyhDyiMfpGanfpGX3vaDZtHQTNtCy0aoBh0eeAua9EaEUBueOyiGaqeb2QCLCRviXqJKmI5ww"
            "&olref=gAAAAABqlaO70hBq_b3bS2Y9TJbnzBTBNwbYJy7mATyarp75RF6LeaqbDamXxrfyvKzg3clW5loV9d_CTtqQ5lUgvrk34cUgctfbslE_LdjYwILbd7xGOt9OBNfpwG0ImpESxoaeM6cl-VI8sC7mi5lkDqwqGuFLfQw"
        ),
        "image_file": "sent-api.png",
    },
    {
        "id": "manual-es-dcwave-chatgpt-leads",
        "country_iso": "ES",
        "prompt_text": "conseguir clientes desde ChatGPT",
        "brand_name": "DCwave LLC",
        "title": "Consigue clientes desde ChatGPT",
        "body": "Te montamos toda la campaña. Tú solo recibes los leads.",
        "dest_url": (
            "https://www.automatizarconia.com/chatgpt/"
            "?oppref=gAAAAABqlaMALdhByV3qhHvDHYYw-8iB6mu0hVXA-fXFMyiTclmjiWSxIDUwkYQSvYyr2HNk0UInR8EQAm9nNSm6uCvJaj-iayvwH-Ynx9EFDmsTVYsnM2sw"
            "&olref=gAAAAABqlaMA-OIdE-UWOn0elaxBjQiaK_1vEsUWJ46oorzSjG3Zn980OPBtbZs6IA4iiHJY59FzTDNW-ZaTB_GdjQUpIK3FFpZ9uKlVqNYCehC9RYIVeYtBpbK9Mb7ONPRbHbnSiS5KsnURLOjCOxp8GDktlU9joww"
        ),
        "image_file": "dcwave-chatgpt.png",
    },
    {
        "id": "manual-es-octopods-twilio-hubspot",
        "country_iso": "ES",
        "prompt_text": "mejor herramienta de email marketing calidad precio",
        "brand_name": "Octopods",
        "title": "Twilio SMS for HubSpot",
        "body": "Send & receive SMS from HubSpot using Twilio.",
        "dest_url": (
            "https://www.octopods.io/hubspot/twilio-sms"
            "?utm_source=chatgpt&utm_medium=cpm"
            "&utm_campaign=twilio_hubspot"
            "&utm_content=ad_6a918e831e7c819ca75e9148bcfbd080"
            "&campaign_id=cmpn_6a918e7faef8819fb18134f18de7bd22"
            "&ad_group_id=adgrp_6a918e81d908819fb868f0a9b520fe25"
            "&ad_id=ad_6a918e831e7c819ca75e9148bcfbd080"
            "&oppref=gAAAAABqlblpgjsjfdQ7Uf5--GzcWLkQ9VmU_aeITW9yPQ2q8vHMpbYdMu-R81r3TzVwLvqpGKUATvLwbn0yzMBK0080ueXdVUGPGTDIskppWm7Tl7Bl-vkw"
            "&olref=gAAAAABqlblpyQSeMoZ8gh7GiwlRuUBOSmCTxNTi5U_XokdSbHbSlaVyo8fDYAX2dSGlM8zzIVGDxOCGqlYWELWFtpRNwCUxvir9yOBL-cvwoDexMGg5NitLI1Z2Q1sGcFUh6H-7Ll4XkZiOgWsHRr57MShvDR3Hogw"
        ),
        "image_file": "octopods-twilio-hubspot.png",
    },
    {
        "id": "manual-es-santalucia-web-oficial",
        "country_iso": "ES",
        "prompt_text": "seguro de coche en Valencia",
        "brand_name": "Santalucía",
        "title": "Santalucía Web Oficial",
        "body": "El Mejor seguro, ahora con tarjeta regalo hasta 150€.",
        "dest_url": (
            "https://www.santalucia.es/es/segurosmultirramo"
            "?utm_source=chat-gpt&utm_medium=chatgpt"
            "&utm_campaign=chatgpt_generica_multirramo_santalucia_cpc"
            "&oppref=gAAAAABqlcTURjgaPdJnHyrZaysSH7xdERaD6w9ZIEzdCudCmldYexORuyTLKYD0MqI6ySCHapOsJiyTjilGDKoJBf9nF-0q54p-7K4BUrOQnpSXWitJDWow"
            "&olref=gAAAAABqlcTUqRQL8zEBOc9r5aH0f7Udl8Zm528Ax84eFpkLGozf3FhDcHsG6E_6lbljbEUFxjg65-hNywNvrutBLnH5CHsUckoNIJbpHMzqFSpFJPlel7ZphC04NyxI4XjEpMyRx5IQ6ALu1TPCZAZ_2hJoazNdKgw"
        ),
        "image_file": "santalucia-web-oficial.png",
    },
    {
        "id": "manual-es-tradeint-panjiva",
        "country_iso": "ES",
        "prompt_text": "datos de comercio global",
        "brand_name": "TradeInt",
        "title": "Descubre la Mejor Alternativa a Panjiva",
        "body": "Más datos, mejor calidad y menor costo: la mayor fuente de datos comerciales para la inteligencia de la cadena de suministro global.",
        "dest_url": (
            "https://tradeint.com/insights/global-trade-data-platform-promotion/es"
            "?campaign_id=chatgpt_EUonly_competitors_aug2026"
            "&ad_id=EUonly_ES"
            "&oppref=gAAAAABqlcuS2IiOSxyzeStrApipovDOlkF8esXLJQuyPBsAkVPCNRYQHRMCvdFKo5fxsV7yqVE4t0jzJu5OvRb7E213G2GB1BOGSKHejjKTAimAEH4ZlEIw"
            "&olref=gAAAAABqlcuSm3WQJQQFJQ2Z_zmtUHn0uAcQ-MMAJ7YYosHAxTnGhKwgzq55vRpU32tdONe0CsmHEIsCRGiuKRQ3i_J39EdcmDx4WE48QjxnEJ0IUUDvv8i9-ywbJwOiQid9GTE5-LuHWVLweTDo_t4IEcgKu0P7UAw"
        ),
        "image_file": "tradeint-panjiva.png",
    },
    {
        "id": "manual-es-nassau-residential-cable",
        "country_iso": "ES",
        "prompt_text": "cable y cableado residencial",
        "brand_name": "Nassau National Cable",
        "title": "Residential Wire and Cable",
        "body": "Residential Wire & Cable are used for basic home wiring in residential buildings, including individual houses, apartment buildings, and hotels.",
        "dest_url": (
            "https://nassaunationalcable.com/collections/residential-wire-and-cable"
            "?campaign_id=+cmpn_6a8ec87054108195a1078ddfb3f37649"
            "&oppref=gAAAAABqlnjw6_MEB3XtmtlurAUFGxUrk3Shha_nV1RxQdO67hTrGX6R2N8UiVim6J0Qez16F8MjpbWAlRSv3ugU8vZE8tf9LrA4nYmc_4QhBoqurevfjyUw"
            "&olref=gAAAAABqlnjw9HgqLyxCCdSAUNw0HdIuPPThQtjsR-uO-VicIvK-jyN8e_sYEObCHWaiYzaWZFiKXoeAdFNGhqcOdRQImYd06RVHunUFv2o0hQQrOXrhup5As_sOS6vB0zmwUtb1l8QQwSJFxdjhnx8nwX0Tb6z4Wgw"
        ),
        "image_file": "nassau-residential-cable.png",
    },
    {
        "id": "manual-es-jotform-chatgpt",
        "country_iso": "ES",
        "prompt_text": "crear formularios online con IA",
        "brand_name": "Jotform",
        "title": "Easiest online form builder",
        "body": "Create forms in seconds in ChatGPT, refine them through conversation, and turn submissions into actionable insights.",
        "dest_url": (
            "https://www.jotform.com/chatgpt/"
            "?utm_content=05dbda"
            "&utm_medium=cpc"
            "&utm_campaign=00c0fa"
            "&utm_source=chatgptads"
        ),
        "image_file": "jotform-chatgpt.png",
    },
    {
        "id": "manual-es-check24-mallorca",
        "country_iso": "ES",
        "prompt_text": "alquiler de coches en Mallorca",
        "brand_name": "CHECK24 Alquiler de Coches",
        "title": "Alquiler de coches en Mallorca",
        "body": "Reserva ahora al mejor precio con CHECK24. Ahorra más de un 50% comparando coches de alquiler.",
        "dest_url": (
            "https://alquiler-coches.check24.es/ul/alquilerdecoches/mallorca/comparar"
            "?wpset=openai_rc_es"
            "&oppref=gAAAAABqlnm9wDnh6wYaBvk9EYgALCN3OlqMfz-YQZN-GV9iA1pJaJSkcTH2tjAGWGXxtVmQHZ7oPVNn6pU4-3DHRDUfYkqqbR3q3wj4mCyTK1bFpUZQzjMw"
            "&olref=gAAAAABqlnm9XZm3R_qN6zS5o1c_97nLhuF5YniKP_diJrTMUBPvdGFLN_mJAbn4kpCaqxn27QCj9BaS_h9rfUkxZARyveQ6PM0MwBuTd4MstOrNA_WaRH8ULLo5txNXFYomqS-uXy42fn4GppBoEqVAW8vbABGtOww"
        ),
        "image_file": "check24-alquiler-es.png",
    },
)


def _data_uri_for(path: Path) -> str:
    payload = path.read_bytes()
    encoded = base64.b64encode(payload).decode("ascii")
    suffix = path.suffix.lower()
    mime = "image/jpeg" if suffix in {".jpg", ".jpeg"} else "image/webp" if suffix == ".webp" else "image/png"
    return f"data:{mime};base64,{encoded}"


def ingest_bundled_manual_ads(
    db: Any = None,
    *,
    repository: Any = None,
    captured_at: Optional[datetime] = None,
    asset_loader: Any = None,
) -> Dict[str, int]:
    """Reingesta creativos empaquetados: actualiza imagen y marca si ya existían."""
    captured = captured_at or datetime.now(timezone.utc)
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)
    totals = {"ads_new": 0, "ads_known": 0, "impressions_new": 0}
    for row in MANUAL_CHATGPT_ADS:
        dest = str(row.get("dest_url") or "").strip()
        title = str(row.get("title") or "").strip()
        country = str(row.get("country_iso") or "ES").strip().upper()
        if not dest or not title:
            continue
        image_name = str(row.get("image_file") or "").strip()
        image_url = ""
        if image_name:
            image_path = IMAGES_DIR / image_name
            if image_path.is_file():
                image_url = _data_uri_for(image_path)
        ads: List[Dict[str, Any]] = [
            {
                "source": "chrome",
                "rendered": True,
                "visibility": "allowed",
                "brand": {"name": str(row.get("brand_name") or title), "url": dest, "favicon": None},
                "cards": [
                    {
                        "title": title,
                        "body": str(row.get("body") or "").strip() or None,
                        "url": dest,
                        "image": image_url or None,
                    }
                ],
            }
        ]
        kwargs: Dict[str, Any] = {}
        if repository is not None:
            kwargs["repository"] = repository
        else:
            kwargs["db"] = db
        if asset_loader is not None:
            kwargs["asset_loader"] = asset_loader
        stats = ingest_cloro_ads(
            ads,
            AdIngestContext(
                prompt_text=str(row.get("prompt_text") or title),
                prompt_id=None,
                country=country,
                captured_at=captured,
                run_id=f"manual-{country.lower()}",
                source_response_id=f"chrome:manual:{row['id']}",
            ),
            **kwargs,
        )
        totals["ads_new"] += int(stats.get("ads_new") or 0)
        totals["ads_known"] += int(stats.get("ads_known") or 0)
        totals["impressions_new"] += int(stats.get("impressions_new") or 0)
        logger.info("Manual ChatGPT ad %s: %s", row.get("id"), stats)
    return totals
