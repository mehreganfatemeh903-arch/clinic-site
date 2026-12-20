"use strict";
const form=document.getElementById("generate-form");
if(form)form.addEventListener("submit",async event=>{
 event.preventDefault();
 const result=document.getElementById("generate-result");
 const button=form.querySelector("button");
 button.disabled=true; result.textContent="در حال تولید نوبت‌ها…";
 try{
  const response=await fetch(form.action,{method:"POST",body:new FormData(form),headers:{"X-Requested-With":"XMLHttpRequest"},credentials:"same-origin"});
  const data=await response.json();
  result.textContent=response.ok&&data.ok?data.message:("خطا: "+(data.error||"درخواست انجام نشد"));
 }catch(_){result.textContent="ارتباط با سرور برقرار نشد.";}
 finally{button.disabled=false;}
});
