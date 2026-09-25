import { describe, expect, it } from 'vitest';
import { cameraPresetPose } from './StructureView';

describe('3D camera presets',()=>{
 it('defaults perspective to a clearly tilted, oblique research view',()=>{
  const pose=cameraPresetPose('perspective');
  expect(pose.azimuth*180/Math.PI).toBeCloseTo(32,0);
  expect(pose.elevation*180/Math.PI).toBeCloseTo(53,0);
  expect(pose.position[1]).toBeGreaterThan(pose.position[0]);
  expect(pose.position[1]).toBeGreaterThan(pose.position[2]);
  expect(pose.up).toEqual([0,1,0]);
 });
 it('keeps TOP overhead and north-referenced',()=>{
  const pose=cameraPresetPose('top');
  expect(pose.position[0]).toBe(0);
  expect(pose.position[1]).toBeGreaterThan(17);
  expect(pose.position[2]).toBeCloseTo(0,1);
  expect(pose.up).toEqual([0,0,1]);
 });
 it('sets LOW to an intentionally shallow but non-clipping angle',()=>{
  const pose=cameraPresetPose('low');
  expect(pose.elevation*180/Math.PI).toBeCloseTo(27,0);
  expect(Math.hypot(...pose.position)).toBeCloseTo(18,4);
  expect(pose.position[2]).toBeGreaterThan(0);
 });
});
