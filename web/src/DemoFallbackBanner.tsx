import {t,useLanguage} from './i18n';
export function DemoFallbackBanner({flags}: {flags: string[]}) {useLanguage();
  return flags.includes('demo_fallback_used') ? <aside role="alert" className="rounded-xl border-2 border-amber-500 bg-amber-50 p-4 font-semibold text-amber-900">{t("Demo fallback data - not extracted from your pages")}</aside> : null;
}
