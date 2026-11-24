import streamlit as st
import pandas as pd
import io
import fitz
st.set_page_config(page_title='ClaimShield',page_icon='🛡️',layout='wide')
st.title('🛡️ ClaimShield')
st.caption('Know before you claim | Insurance decision support prototype')
st.warning('Educational estimates only. Verify policy terms. Do not upload identifiable medical records. No insurer approval or validated ML prediction is implied.')
with st.sidebar:
 st.header('Policy conditions')
 cap=st.number_input('Room rent limit (₹/day)',0,1000000,5000)
 insured=st.number_input('Remaining sum insured (₹)',0,100000000,500000)
 copay=st.slider('Co-payment (%)',0,100,0)
 prop=st.checkbox('Policy permits proportionate deductions on associated charges',True)
 tenure=st.number_input('Policy tenure (months)',0,1200,36)
 waiting=st.number_input('Applicable waiting period (months)',0,1200,24)
 room=st.number_input('Selected room rent (₹/day)',0,1000000,8000)
 days=st.number_input('Hospital stay (days)',1,365,5)
t1,t2,t3=st.tabs(['Documents & inputs','Risk assessment','What-if simulator'])
with t1:
 for label,key in [('Policy PDF','policy'),('Hospital estimate PDF','bill')]:
  f=st.file_uploader(label,type=['pdf'],key=key)
  if f:
   try:
    with fitz.open(stream=f.getvalue(),filetype='pdf') as doc: txt='\n'.join(p.get_text() for p in doc)
    st.text_area('Extracted text — verify and enter relevant terms manually',txt,height=150,key=key+'text')
    if not txt.strip(): st.info('Scanned document: OCR is not implemented. Enter details manually.')
   except Exception as e: st.error('Unable to read PDF.')
 sample=pd.DataFrame([('Surgeon fees',80000,'associated'),('Operation theatre',40000,'associated'),('Diagnostics',25000,'covered'),('Medicines',50000,'covered'),('Consumables',10000,'excluded'),('Administration',5000,'excluded')],columns=['Expense','Amount','Treatment'])
 csv=st.file_uploader('Optional itemised CSV',type=['csv'])
 if csv:
  try:
   candidate=pd.read_csv(csv)
   assert list(candidate.columns)==list(sample.columns)
   candidate['Amount']=pd.to_numeric(candidate['Amount'])
   assert candidate.Amount.ge(0).all() and candidate.Treatment.isin(['covered','associated','excluded','waiting']).all()
   sample=candidate
  except Exception: st.error('Invalid CSV; using sample. Required columns: Expense, Amount, Treatment.')
 st.caption('Sample classifications are assumptions. Edit them using verified policy wording.')
 items=st.data_editor(sample,num_rows='dynamic',column_config={'Amount':st.column_config.NumberColumn(min_value=0,required=True),'Treatment':st.column_config.SelectboxColumn(options=['covered','associated','excluded','waiting'],required=True)},use_container_width=True)
 items=items.dropna(subset=['Expense','Amount','Treatment'])
def calculate(r):
 rows=[('Room rent',r*days,max(0,r-cap)*days,'Room limit')]
 for _,i in items.iterrows():
  a=max(0,float(i.Amount)); t=i.Treatment
  d=a if t=='excluded' or (t=='waiting' and tenure<waiting) else a*max(0,1-cap/r) if t=='associated' and prop and r>0 else 0
  rows.append((i.Expense,a,d,t))
 df=pd.DataFrame(rows,columns=['Expense','Estimate','Deduction','Reason'])
 total=df.Estimate.sum(); eligible=total-df.Deduction.sum(); co=eligible*copay/100; pay=min(insured,eligible-co)
 df['Risk']=df.apply(lambda x:'Potentially covered' if x.Deduction==0 else 'At risk' if x.Deduction>=x.Estimate else 'Partial',axis=1)
 return df,total,pay,total-pay,co,max(0,eligible-co-pay)
df,total,pay,oop,co,short=calculate(room)
fmt=lambda x:f'₹{x:,.0f}'
with t2:
 a,b,c=st.columns(3); a.metric('Hospital estimate',fmt(total)); b.metric('Estimated payment',fmt(pay)); c.metric('Potential out-of-pocket',fmt(oop))
 st.progress(float(pay/total) if total else 0)
 st.dataframe(df,use_container_width=True,hide_index=True)
 st.write('Co-payment:',fmt(co),' | Sum insured shortfall:',fmt(short))
 report=pd.concat([df,pd.DataFrame([{'Expense':'Co-payment','Deduction':co},{'Expense':'Sum insured shortfall','Deduction':short},{'Expense':'Total','Estimate':total,'Deduction':oop}])],ignore_index=True)
 st.download_button('Export assessment',report.to_csv(index=False),'assessment.csv','text/csv')
with t3:
 alternative=st.number_input('Alternative room rent (₹/day)',0,1000000,min(room,cap))
 _,_,_,new,_,_=calculate(alternative)
 a,b,c=st.columns(3);a.metric('Current out-of-pocket',fmt(oop));b.metric('Alternative out-of-pocket',fmt(new));c.metric('Potential savings',fmt(oop-new))
 st.bar_chart(pd.DataFrame({'Out-of-pocket':[oop,new]},index=['Current room','Alternative room']))
 st.caption('Other charges held constant. Confirm actual room availability and applicable policy clauses.')
