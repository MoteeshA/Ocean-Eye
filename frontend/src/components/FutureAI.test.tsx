import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PeopleAtRisk, type Impact } from './FutureAI';

const { apiMock } = vi.hoisted(() => ({ apiMock: vi.fn() }));
vi.mock('../lib/api', () => ({ api: apiMock }));

afterEach(() => { cleanup(); apiMock.mockReset(); });

const impact: Impact = {
  status: 'OK', total_people: 25_700_000, total_people_text: '25.7 million', estimated_radii: true,
  zones: [
    { code: '64', name: 'Hurricane-force winds', effect: 'roofs torn off', people: 2_800_000, people_text: '2.8 million', towns: 60 },
    { code: '50', name: 'Storm-force winds', effect: 'weak buildings damaged', people: 17_700_000, people_text: '17.7 million', towns: 219 },
    { code: '34', name: 'Gale-force winds', effect: 'branches down', people: 25_700_000, people_text: '25.7 million', towns: 400 },
  ],
  towns: [{ name: 'Bhubaneswar', country: 'IN', population: 885_363, latitude: 20.27, longitude: 85.83, zone: 'Hurricane-force winds', zone_code: '64', first_gales: '2019-05-03T00:00Z', hours_until_gales: 6 }],
  countries: [{ country: 'IN', people: 25_000_000 }],
  overlay: { image: 'data:image/png;base64,AAAA', coordinates: [[80, 25], [90, 25], [90, 15], [80, 15]] },
  method: 'GeoNames towns inside each zone.', track_window: ['2019-04-26T00:00Z', '2019-05-04T00:00Z'],
};

describe('PeopleAtRisk', () => {
  it('shows people per wind zone, draws the zones and counts hospitals on request', async () => {
    const onOverlay = vi.fn();
    const onHospitals = vi.fn();
    apiMock.mockResolvedValueOnce(impact);
    render(<PeopleAtRisk url="/impact" hospitalsUrl="/hosp" onOverlay={onOverlay} onHospitals={onHospitals} />);
    expect(await screen.findByText('25.7 million', { selector: 'b' })).toBeTruthy();
    expect(screen.getByText('Hurricane-force winds')).toBeTruthy();
    expect(screen.getByText(/First gales reach Bhubaneswar in about 6 hours/)).toBeTruthy();
    await waitFor(() => expect(onOverlay).toHaveBeenLastCalledWith(impact.overlay));

    apiMock.mockResolvedValueOnce({ count: 42, capped: false, items: [{ name: 'AIIMS', latitude: 20.2, longitude: 85.8 }] });
    fireEvent.click(screen.getByText('Find hospitals in the path'));
    expect(await screen.findByText(/42 hospitals within 80 km/)).toBeTruthy();
    expect(onHospitals).toHaveBeenCalledWith([{ name: 'AIIMS', latitude: 20.2, longitude: 85.8 }]);
    expect(apiMock).toHaveBeenLastCalledWith('/hosp');

    fireEvent.click(screen.getByLabelText(/Wind zones on map/));
    await waitFor(() => expect(onOverlay).toHaveBeenLastCalledWith(null));
  });

  it('says so plainly when the storm stays over open water', async () => {
    apiMock.mockResolvedValueOnce({ ...impact, total_people: 0, zones: [], towns: [], overlay: null });
    render(<PeopleAtRisk url="/impact" hospitalsUrl="/hosp" onOverlay={() => {}} onHospitals={() => {}} />);
    expect(await screen.findByText(/stays over open water/)).toBeTruthy();
  });
});
