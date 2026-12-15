// Marble can populate text_prompt even when the creator supplied only an image.
export function appendDescription(container,data){
 const text=data.text_prompt||data.marble_detail?.generation_input?.prompt?.text_prompt
 if(!text?.trim())return
 const details=document.createElement('details')
 const summary=document.createElement('summary')
 summary.textContent='Description'
 const body=document.createElement('p')
 body.textContent=text
 details.append(summary,body)
 container.append(details)
}
