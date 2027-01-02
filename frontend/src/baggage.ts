// Airline baggage allowances copied from each airline's official page (checked 2027-01-02).
// Bag fees are not published as a fixed price on these pages, so fees stay "Not confirmed".
export type BaggageRule = { name: string; text: string; url: string };

export const BAGGAGE_RULES: Record<string, BaggageRule> = {
  airblue: {
    name: "Airblue",
    text: "Airblue: 7 kg hand carry on all fares; checked bag not allowed on Value, 1 bag of 20 kg on Flexi, 1 bag of 30 kg on Xtra.",
    url: "https://www.airblue.com/flightinfo/ticketterms/",
  },
  airsial: {
    name: "AirSial",
    text: "AirSial: 7 kg hand carry (1 piece); checked allowance listed as 20 kg (1 piece).",
    url: "https://www.airsial.com/baggage",
  },
  pia: {
    name: "PIA",
    text: "PIA: 7 kg hand carry in Economy; checked allowance depends on the fare rules on your ticket.",
    url: "https://www.piac.com.pk/facilities/baggage-guide",
  },
  flyjinnah: {
    name: "Fly Jinnah",
    text: "Fly Jinnah: checked bags on domestic flights can be booked as 23 kg, 30 kg or 46 kg.",
    url: "https://www.flyjinnah.com/en/help/faqs/frequently-asked-questions/baggage/checked-baggage",
  },
};

export function baggageFor(airline: string): BaggageRule | null {
  const key = airline.toLowerCase().replace(/[^a-z]/g, "");
  if (key.includes("airblue")) return BAGGAGE_RULES.airblue;
  if (key.includes("airsial")) return BAGGAGE_RULES.airsial;
  if (key.includes("jinnah")) return BAGGAGE_RULES.flyjinnah;
  if (key.includes("pakistaninternational") || key === "pia") return BAGGAGE_RULES.pia;
  return null;
}
