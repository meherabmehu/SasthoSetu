// Shared 24-unit outline icons. Keep the accessible name on the control.
const paths = {
  mic: 'M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1m-7 8v4m-4 0h8',
  pulse: 'M2 12h5l3-8 4 16 3-8h5',
  home: 'M3 10l9-7 9 7v11h-7v-7h-4v7H3Z',
  care: 'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0Zm-2 6 6 6M7 10h6m-3-3v6',
  visits: 'M3 6h18v15H3ZM7 3v6m10-6v6M3 11h18m-13 5h3',
  records: 'M3 5h7l2 3h9v12H3ZM9 14h6m-3-3v6',
  account: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21a8 7 0 0 1 16 0',
  doctor: 'M5 3H3v6a5 5 0 0 0 10 0V3h-2M8 14v1a6 6 0 0 0 12 0v-2m2-2a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  hospital: 'M4 21V3h16v18M2 21h20m-12 0v-6h4v6M9 9h6m-3-3v6',
  pill: 'M4 13 13 4a5 5 0 0 1 7 7l-9 9a5 5 0 0 1-7-7ZM8 9l7 7',
  verify: 'M12 2 3 6v5q0 7 9 11 9-4 9-11V6ZM8 12l3 3 5-6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  bell: 'M4 17h16l-2-4V9a6 6 0 0 0-12 0v4Zm6 3q2 3 4 0',
  labs: 'M9 3h6m-5 0v7L4 20q0 1 1 1h14q1 0 1-1l-6-10V3M8 14h8',
  map: 'M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2ZM9 3v16m6-14v16',
  scan: 'M8 3H3v5m13-5h5v5M3 16v5h5m8 0h5v-5M3 12h18',
};
export function icon(name) {
  return `<svg class="ui-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
}
