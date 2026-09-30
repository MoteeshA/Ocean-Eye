import {render,screen,cleanup} from '@testing-library/react';
import {afterEach,it,expect} from 'vitest';
import AdtSceneResult from './AdtSceneResult';
afterEach(cleanup);
it('identifies weak algorithm-labelled predictions without calling them expert truth',()=>{
 render(<AdtSceneResult scene={{status:'LOW_VALIDATION_SKILL',class:'CURVED_BAND',label_source:'NOAA algorithm labels',validation:{balanced_accuracy:.356,storm_count:3},probabilities:{CURVED_BAND:.7,CDO:.3}}}/>);
 expect(screen.getByText(/Low validation skill/).textContent).toContain('35.6%');
 expect(screen.getByText(/NOAA algorithm labels/)).toBeTruthy();
});
it('does not imply classification when the model is unavailable',()=>{
 const {container}=render(<AdtSceneResult scene={{status:'NOT_TRAINED'}}/>);
 expect(container.textContent).toBe('');
});
