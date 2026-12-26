import type { OnlineSalon, OnlineService } from './api/generated/model'

const service = (
  id: number,
  name: string,
  duration_minutes: number,
  price: string,
  people: number[],
  price_max: string | null = null,
): OnlineService => ({ id, name, duration_minutes, price, price_max, people })

/** A salon for tests: Ania (7) does the nails, Kasia (8) some of them, Ola (9) the face. */
export const makeSalon = (values: Partial<OnlineSalon> = {}): OnlineSalon => ({
  name: 'Salon Demo',
  address: 'ul. Przykładowa 1, Warszawa',
  phone: '22 555 01 23',
  review_link: 'https://example.com/reviews',
  opening_hours: [],
  color: '#0f5f59',
  logo_version: '',
  welcome_text: '',
  terms: '',
  privacy_notice: '',
  cancel_limit_hours: 24,
  turnstile_site_key: '',
  categories: [
    {
      id: 1,
      name: 'Paznokcie',
      services: [
        service(1, 'Manicure hybrydowy', 90, '130.00', [7, 8]),
        service(2, 'Pedicure hybrydowy', 75, '160.00', [7]),
      ],
    },
    {
      id: 2,
      name: 'Twarz',
      services: [
        service(3, 'Oczyszczanie wodorowe', 60, '220.00', [9]),
        service(4, 'RF mikroigłowe', 60, '450.00', [9], '600.00'),
      ],
    },
  ],
  people: [
    { id: 7, name: 'Ania' },
    { id: 8, name: 'Kasia' },
    { id: 9, name: 'Ola' },
  ],
  ...values,
})
