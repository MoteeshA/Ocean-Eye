import {describe,expect,it} from 'vitest';
import {formatAge} from './raster';

describe('NRT data age formatting',()=>{
 const now=Date.parse('2026-09-24T15:00:00Z');
 it('formats minutes, hours, and days from the source timestamp',()=>{
  expect(formatAge('2026-09-24T14:18:00Z',now)).toBe('42 min');
  expect(formatAge('2026-09-24T11:00:00Z',now)).toBe('4 h 0 min');
  expect(formatAge('2026-09-23T12:00:00Z',now)).toBe('1 d 3 h');
 });
 it('does not show a negative age for future-dated source values',()=>{
  expect(formatAge('2026-09-24T16:00:00Z',now)).toBe('0 min');
 });
 it('handles missing and malformed source times',()=>{
  expect(formatAge('',now)).toBe('—');
  expect(formatAge('not-a-time',now)).toBe('—');
 });
});
