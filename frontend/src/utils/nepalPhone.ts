/**
 * Strict Nepal (+977) WhatsApp mobile number validator & normalizer
 * matching Classora's backend NTA numbering plan rules.
 *
 * Valid 10-digit Nepal mobile prefixes:
 * - NTC: 984, 985, 986, 974, 975, 976
 * - Ncell: 980, 981, 982, 970
 * - Smart/Other licensed mobile: 961, 962, 988
 */

export type FormLanguage = 'en' | 'ne';

const NEPAL_STRICT_MOBILE_RE = /^(?:98[0124568]|97[0456]|96[12])\d{7}$/;

export interface NepalPhoneValidationResult {
  valid: boolean;
  normalizedE164: string | null;
  errorEn: string | null;
  errorNe: string | null;
}

export function validateNepalWhatsAppPhone(raw: string): NepalPhoneValidationResult {
  const cleaned = raw.trim().replace(/[\s\-().]+/g, '');
  if (!cleaned) {
    return {
      valid: false,
      normalizedE164: null,
      errorEn: 'Guardian WhatsApp mobile number is required.',
      errorNe: 'अभिभावकको व्हाट्सएप मोबाइल नम्बर अनिवार्य छ।',
    };
  }

  let working = cleaned.startsWith('00') ? `+${cleaned.slice(2)}` : cleaned;
  let local = working;

  if (working.startsWith('+')) {
    if (!working.startsWith('+977')) {
      return {
        valid: false,
        normalizedE164: null,
        errorEn: 'Classora currently supports Nepal (+977) mobile numbers only.',
        errorNe: 'Classora ले हाल नेपाल (+977) का मोबाइल नम्बरहरू मात्र समर्थन गर्दछ।',
      };
    }
    local = working.slice(4);
    if (local.startsWith('0')) local = local.slice(1);
  } else if (working.startsWith('977') && working.length >= 12) {
    local = working.slice(3);
    if (local.startsWith('0')) local = local.slice(1);
  } else if (working.startsWith('0') && working.length === 11) {
    local = working.slice(1);
  }

  if (!/^\d{10}$/.test(local) || !NEPAL_STRICT_MOBILE_RE.test(local)) {
    return {
      valid: false,
      normalizedE164: null,
      errorEn: 'Enter a valid Nepal mobile number (e.g. 98XXXXXXXX or +97798XXXXXXXX).',
      errorNe: 'कृपया मान्य नेपाली मोबाइल नम्बर प्रविष्ट गर्नुहोस् (जस्तै: 98XXXXXXXX वा +97798XXXXXXXX)।',
    };
  }

  return {
    valid: true,
    normalizedE164: `+977${local}`,
    errorEn: null,
    errorNe: null,
  };
}

export const GUARDIAN_WHATSAPP_COPY: Record<
  FormLanguage,
  {
    fieldLabel: string;
    helperText: string;
    placeholder: string;
    countryBadge: string;
    consentLabel: string;
    chargeNotice: string;
    optionalConsentNote: string;
  }
> = {
  en: {
    fieldLabel: 'Guardian WhatsApp Number *',
    helperText:
      "Enter your parent or guardian's active WhatsApp mobile number. Classora uses this number for important academic notifications and assignment reminders.",
    placeholder: '98XXXXXXXX',
    countryBadge: '🇳🇵 +977 (Nepal)',
    consentLabel:
      'I agree to receive important academic notifications and assignment reminders from Classora through WhatsApp.',
    chargeNotice:
      'Note: WhatsApp notifications may incur messaging charges for Classora, not necessarily for the guardian. You can withdraw WhatsApp consent at any time from your student profile.',
    optionalConsentNote:
      'Entering a guardian WhatsApp number is required, while WhatsApp notification consent is recorded separately. Classora will never send WhatsApp notifications without recorded consent.',
  },
  ne: {
    fieldLabel: 'अभिभावकको व्हाट्सएप नम्बर *',
    helperText:
      'आफ्नो अभिभावकको सक्रिय व्हाट्सएप मोबाइल नम्बर प्रविष्ट गर्नुहोस्। Classora ले यो नम्बर महत्त्वपूर्ण शैक्षिक सूचना र गृहकार्य सम्झनाका लागि प्रयोग गर्दछ।',
    placeholder: '98XXXXXXXX',
    countryBadge: '🇳🇵 +977 (नेपाल)',
    consentLabel:
      'म Classora बाट व्हाट्सएपमार्फत महत्त्वपूर्ण शैक्षिक सूचनाहरू र गृहकार्य सम्झनाहरू प्राप्त गर्न सहमत छु।',
    chargeNotice:
      'नोट: व्हाट्सएप सूचनाहरू पठाउँदा Classora लाई सन्देश शुल्क लाग्न सक्छ, अभिभावकलाई होइन। तपाईंले आफ्नो विद्यार्थी प्रोफाइलबाट कुनै पनि समयमा सहमति फिर्ता लिन सक्नुहुन्छ।',
    optionalConsentNote:
      'अभिभावकको व्हाट्सएप नम्बर अनिवार्य छ, तर व्हाट्सएप सूचना सहमति अलग रूपमा रेकर्ड गरिन्छ। सहमति बिना Classora ले व्हाट्सएप सन्देश पठाउँदैन।',
  },
};
