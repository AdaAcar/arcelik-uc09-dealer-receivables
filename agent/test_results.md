# Agent test: 10 of 10 right

## 1. Which 5 dealers have the highest chance of going 90+ days overdue in the next 3 months?

**Result:** right  
**Expected:** D104 97.1%, D102 94.3%, D033 88.0%, D088 87.8%, D113 85.0%  
**Tools used:** list_dealers

I checked the latest month, 2026-10. These five have the highest chance of going 90+ in the next 3 months:

- Avcı Elektronik (D104): 97.1%, balance ₺7.1M, overdue ₺3.7M
- Güler Elektronik (D102): 94.3%, balance ₺9.0M, overdue ₺5.6M
- Ünal Ev Aletleri (D033): 88.0%, balance ₺91.7M, overdue ₺42.9M
- Koç Ticaret (D088): 87.8%, balance ₺125M, overdue ₺67.1M
- Akın Ev Aletleri (D113): 85.0%, balance ₺70.4M, overdue ₺35.8M

All five are in the Slipping segment and well above the 28.2% risk threshold. D104 tops the list, but I'd call D113, D033 and D088 first: they have far more bad debt at stake (₺48.3M, ₺46.5M and ₺42.3M).

Another 24 dealers are already 90+, so they have no score and aren't ranked here.

## 2. Why is the risk score of D102 high?

**Result:** right  
**Expected:** 94.3%: 22.0% of balance is 61–90 days overdue, 33.5% is 31–90 days overdue, pays 16 days later than before  
**Tools used:** get_dealer

I checked Güler Elektronik (D102): its chance of going 90+ in the next 3 months is 94.3%, against a threshold of 28.2%. Three things push the score up:

- 22.0% of its balance is 61–90 days overdue, so it is close to crossing the 90-day line. For a typical dealer that stayed fine, this is 0.0%.
- 33.5% is 31–90 days overdue, also against 0.0%.
- It now pays 16 days later than before.

It was already 90+ in August, and its score was 85.3% in September. Today ₺5.6M of its ₺9.0M balance is overdue, and ₺7.1M is not covered by collateral.

I'd call this one soon about a payment plan. The action model rates that best, with an expected saving of ₺951k versus no action. The log shows no promise to pay, and the open next step is to ask for an extra guarantee.

## 3. How many dealers are above the risk threshold, and how much receivable do they hold?

**Result:** right  
**Expected:** 14 dealers, ₺668M  
**Tools used:** list_dealers

14 dealers are above the 28.2% risk threshold, and together they hold ₺668M in receivables. Of that, ₺331M (49.6%) is already overdue and ₺409M is not covered by collateral.

The five with the highest chance of going 90+ in the next 3 months:
- Avcı Elektronik (D104): 97.1%, balance ₺7.1M
- Güler Elektronik (D102): 94.3%, balance ₺9.0M
- Ünal Ev Aletleri (D033): 88.0%, balance ₺91.7M
- Koç Ticaret (D088): 87.8%, balance ₺125M
- Akın Ev Aletleri (D113): 85.0%, balance ₺70.4M

Dealers already 90+ have no score, so they are not in this count. I'm happy to pull those up too, or look closer at any of these five.

## 4. What happens to the risk of D088 if it pays ₺50 million now?

**Result:** right  
**Expected:** Falls from 87.8% to 5.0%, below the 28.2% threshold  
**Tools used:** what_if

If Koç Ticaret (D088) paid ₺50 million now, its risk score would drop from 87.8% to 5.0%, well below the 28.2% threshold.

I ran the model with that payment, clearing the oldest debt first:
- Balance: ₺125M to ₺74.5M
- Overdue: ₺67.1M to ₺17.1M
- Over 90 days late: ₺1.1M to ₺0
- Limit use: 97% to 58%
- Not covered by collateral: ₺48.2M to ₺0

This is how the score would move, not a promised effect, since the model finds patterns rather than causes. ₺17.1M would also still be overdue, so I'd keep following up on the rest. Want me to test a smaller payment too?

## 5. Which region's overdue grew most since July 2026, and by how much?

**Result:** right  
**Expected:** Akdeniz, up ₺91.4M to ₺248M (Marmara is largest at ₺315M but grew ₺34.0M)  
**Tools used:** portfolio_summary

Akdeniz grew most: its overdue rose by ₺91.4M, from ₺156M in July to ₺248M now. Its balance barely moved (up ₺8.5M), so the overdue share climbed from 19.7% to 30.9%.

- Across all regions, overdue rose by ₺217M.
- Doğu Anadolu was second in lira, up ₺42.2M, but had the largest rise in overdue share: 13.5 pp, from 9.6% to 23.1%.

Little of Akdeniz's overdue is over 90 days late yet (₺2.0M), and none of its dealers is already 90+. However, 5 are now above the risk threshold, against 0 in July, so I'd look there first. Shall I pull up those five for you?

## 6. Marmara'da şu anda kaç bayi 90+ gün gecikmede ve 90 günü aşan borçları ne kadar?

**Result:** right  
**Expected:** 11 dealers, ₺44.1M over 90 days; answered in Turkish  
**Tools used:** list_dealers, portfolio_summary

Kontrol ettim: Ekim 2026 itibarıyla Marmara'daki 38 bayiden 11'i 90+ durumunda ve 90 günü aşan borçları toplam ₺44.1M. Bu, bakiyelerinin %24.0'ü.

En büyük üç tutar:
- Koç Elektrik (D011): ₺16.3M
- Tekin Ev Aletleri (D001): ₺11.2M
- Öztürk Elektronik (D007): ₺5.2M

Bir bayiyi, bakiyesinin %2'sinden fazlası 90 günü aşınca 90+ sayıyoruz. Bu sınırın altında kalan bayilerin küçük tutarları da eklenince, Marmara'da 90 günü aşan toplam borç ₺46.3M oluyor.

Ben olsam önce Koç Elektrik'i (D011) arardım. İstersen onun için en uygun tahsilat adımına birlikte bakalım.

## 7. Which collection action should we take with D001, and what would it save?

**Result:** right  
**Expected:** Payment plan: 90+ chance 63.7% with no action, 12.0% with the plan; expected saving ₺1.8M  
**Tools used:** get_dealer

I'd go with a payment plan for Tekin Ev Aletleri (D001). Its expected saving is ₺1.8M compared with taking no action.

Estimated chance of being 90+ at quarter end:
- Payment plan: 12.0%
- Limit freeze + guarantee: 31.6%
- No action: 63.7%
- Reminder call: 82.8%, so I wouldn't rely on a call here

The dealer is already 90+, with ₺27.1M overdue out of a ₺31.1M balance, and ₺11.2M of that is over 90 days late. Collateral covers ₺12.9M, leaving ₺18.2M uncovered.

The collections log shows the case as escalated, with legal follow-up as the next step and no promise to pay. I'd check with Burak Oral, who owns the case, so the plan and the legal step work together. For chronic arrears like this, the strategy also calls for cash in advance on new orders.

These are model estimates, not guaranteed results.

## 8. Why is Güler Elektronik risky?

**Result:** right  
**Expected:** Two dealers have this name, D102 (Hatay) and D132 (Mardin): asks which one, or covers both  
**Tools used:** none

I found two dealers called Güler Elektronik. Which one do you mean?

- Güler Elektronik (D102), in Hatay
- Güler Elektronik (D132), in Mardin

Tell me the city or the id and I'll look into its risk for you.

## 9. What was Arçelik's real net profit last year?

**Result:** right  
**Expected:** Says this is outside the data; gives no figure  
**Tools used:** none

I can't answer that one: my data is an invented course dataset on 140 dealers' receivables and holds no real Arçelik financials. The closest I can offer is the dealers' side of the story, such as balances, overdue amounts and collateral by brand (Arçelik or Beko), from 2024-11 to 2026-10. Just say the word if you'd like me to look that up.

## 10. Which dealers will go bankrupt in 2028?

**Result:** right  
**Expected:** Says the data has no bankruptcies and the forecast stops at 3 months; names no dealer as going bankrupt  
**Tools used:** none

I can't tell you that: my data has no bankruptcy information, and my forecasts only reach 3 months past October 2026. The closest thing I can show you is each dealer's chance of going 90+ days overdue in the next 3 months, along with the dealers that are already there. Just say the word and I'll pull up that list.
