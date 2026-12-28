import type { MetadataRoute } from "next";

/** Bots: cada visita a una página dinámica gasta CPU de Vercel (el plan gratuito pausó la web el 25-dic-2026 por eso).
 *  Fuera los rastreadores de IA y las páginas con filtros (?tema=, ?q=…), que son infinitas para un bot. */
export default function robots(): MetadataRoute.Robots {
  const ai = ["GPTBot", "ChatGPT-User", "OAI-SearchBot", "CCBot", "ClaudeBot", "Claude-Web", "anthropic-ai", "PerplexityBot",
    "Bytespider", "Amazonbot", "Applebot-Extended", "Google-Extended", "meta-externalagent", "FacebookBot", "Diffbot",
    "ImagesiftBot", "Omgilibot", "cohere-ai", "YouBot", "AhrefsBot", "SemrushBot", "MJ12bot", "DotBot", "PetalBot", "DataForSeoBot"];
  return {
    rules: [
      ...ai.map((userAgent) => ({ userAgent, disallow: "/" })),
      { userAgent: "*", allow: "/", disallow: ["/api/", "/*?*", "/es/noticias/hemeroteca", "/en/noticias/hemeroteca", "/es/noticias/descartadas", "/en/noticias/descartadas"], crawlDelay: 10 },
    ],
  };
}
