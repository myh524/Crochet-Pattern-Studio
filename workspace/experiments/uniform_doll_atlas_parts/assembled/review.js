const app=window.__crochetStudio
if(location.search.includes('load')){
 const blob=await (await fetch('/uniform.cro3d')).blob(),dt=new DataTransfer(),input=document.querySelector('#fileImportInput')
 dt.items.add(new File([blob],'uniform.cro3d'))
 input.files=dt.files;input.dispatchEvent(new Event('change'))
 document.querySelector('[data-tab="pattern"]').click()
}
