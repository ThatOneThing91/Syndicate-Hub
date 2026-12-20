// Worker-only adapter: binary modules are uploaded with the Worker.
import {Resvg,initWasm} from './vendor/resvg.mjs';
import wasm from './vendor/resvg.wasm';
import regular from './vendor/Inter-Regular.ttf';
import bold from './vendor/Inter-Bold.ttf';
import {renderIndexChart} from './item-index-chart.mjs';
let initialized;
export async function renderItemIndexChart(area,page,options={}){
 if(!initialized)initialized=initWasm(wasm);
 await initialized;
 return renderIndexChart(area,page,{...options,revision:options.revision||area.sourceRevision||options.manifest?.revision||'',Resvg,fontBytes:[regular,bold]});
}

export const renderWorkerIndexChart=renderItemIndexChart;
