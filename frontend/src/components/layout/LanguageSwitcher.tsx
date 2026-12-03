import { useTranslation } from "react-i18next";

import { SUPPORTED_LANGUAGES, storeLanguage, type Language } from "../../i18n";
import { useMe, useUpdateMe } from "../../lib/auth";
import { cn } from "../../lib/cn";

export function LanguageSwitcher() {
  const { t, i18n } = useTranslation();
  const current = i18n.resolvedLanguage as Language;
  const me = useMe().data;
  const updateMe = useUpdateMe();

  const choose = (language: Language) => {
    storeLanguage(language);
    void i18n.changeLanguage(language);
    // Logged-in users: remember the choice on the account too (used for emails).
    if (me && me.preferred_language !== language) updateMe.mutate({ preferred_language: language });
  };

  return (
    <div role="group" aria-label={t("language.label")} className="flex rounded-md border border-border p-0.5">
      {SUPPORTED_LANGUAGES.map((language) => (
        <button key={language} type="button" lang={language} aria-pressed={current === language}
          onClick={() => choose(language)}
          className={cn("rounded px-3 py-1 text-sm",
            current === language ? "bg-primary text-primary-fg" : "text-fg hover:bg-surface-muted")}>
          {t(`language.${language}`)}
        </button>
      ))}
    </div>
  );
}
