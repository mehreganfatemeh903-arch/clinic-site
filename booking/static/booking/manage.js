"use strict";
for(const id of ["cancel-form","move-form"]){
 const form=document.getElementById(id); if(!form)continue;
 form.addEventListener("submit",async event=>{
  event.preventDefault();
  const message=document.getElementById("message");
  const button=form.querySelector("button"); if(button)button.disabled=true;
  try{
   const response=await fetch(form.action,{method:"POST",body:new FormData(form),headers:{"X-Requested-With":"XMLHttpRequest"},credentials:"same-origin"});
   const data=await response.json();
   message.textContent=response.ok&&data.ok?"درخواست با موفقیت ثبت شد.":("خطا: "+(data.error||"درخواست انجام نشد"));
   if(response.ok&&data.ok)window.location.reload();
  }catch(_){message.textContent="ارتباط با سرور برقرار نشد.";}
  finally{if(button)button.disabled=false;}
 });
}
