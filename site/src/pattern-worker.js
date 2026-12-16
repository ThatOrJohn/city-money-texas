import {decodeYear, relevantYears, paymentCSV} from "./payment-query.js";
import {analyze} from "./pattern-model.js";
let groups;
self.onmessage=async ({data})=>{
  try{
    const {p,base,manifest,calendar,page,index,source}=data;
    if(source){
      const csv=paymentCSV(groups.flatMap(g=>g.rows),source);
      return postMessage({blob:new Blob([csv],{type:"text/csv;charset=utf-8"})});
    }
    if(index!=null) return postMessage({index,records:groups[index].rows});
    if(p){
      const years=relevantYears(manifest.years,p);
      const parts=await Promise.all(years.map(async ({fy})=>{
        const res=await fetch(base+fy+".json");
        if(!res.ok) throw Error();
        return decodeYear(fy,await res.json());
      }));
      groups=analyze(parts.flat(),p,calendar,manifest.anonymous);
    }
    const rows=groups.slice(page*30,page*30+30).map(({rows,...g})=>({...g,lines:rows.length}));
    postMessage({rows,page,size:groups.length});
  }catch{postMessage({error:true});}
};
