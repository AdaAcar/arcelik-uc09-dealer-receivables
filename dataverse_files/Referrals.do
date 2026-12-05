********************************************
* 43 - REFERRALS MASTER FILE               *      
* DATE LAST MODIFIED: 11/7/17              *
* REPLICATION FILE                         *
********************************************

clear
set more off
macro drop _all
capture log close
version 13

// SET MAIN FOLDER

	gl path  "YOUR PATH" //YOUR PATH HERE//
	gl data "$path/dta files"
	gl dofile "$path/do files"
	gl logfile "$path/log files"
	gl tables "$path/tables"
	gl ssc "$path/ado"
	
// CALL USER-WRITTEN COMMANDS

	sysdir set PLUS "${ssc}"

// OPEN LOG FILE AND DATA

	log using "${logfile}/Referrals Do File", smcl replace
	cd "$path"
	use "${data}/Referrals_data.dta", clear
	
// BEGIN ANALYSIS

********************************************;
*           REFERRALS : TABLE 1            *;    
*    DEMOGRAPHIC VARIABLES OF BORROWERS    *;
********************************************;     

	#delimit ;

// GENERATE NEW VARIABLES;

	gen referrer_highschool = (referrer_highedu >=3);
	replace referrer_highschool = . if referrer_highedu ==.;

// TABULATE SUMMARY STATISTICS;

	tabstat referrer_female referrer_age referrer_highschool 
			referrer_disposableincome referrer_requestedamount 
			referrer_requestedterm, s(mean median sd N) f(%12.3fc);

**************************************************************;
*                  REFERRALS : TABLE 2                       *;   
*    BALANCE OF REFERRER CHARACTERISTICS : TREATMENTS        *;
************************************************************** ;  

	#delimit ;
	
// GENERATE NEW VARIABLES; 

	gen app1 = (treatment ==1);
	gen apprep = (treatment ==2);
	gen rep = (treatment ==3);
	gen repapp = (treatment ==4);
	gen referrer_itcmissing = (referrer_itcscore ==0 | referrer_itcscore ==. |
		referrer_itcscore ==.a |referrer_itcscore ==.b |referrer_itcscore ==.c |referrer_itcscore ==.d);
	replace referrer_itcscore = 0 if referrer_itcscore ==.;
	gen referrer_gov = (referrer_jobtype ==1);
	gen referrer_clean = (referrer_jobtype ==2);
	gen referrer_secure = (referrer_jobtype ==3);
	gen referrer_retail = (referrer_jobtype ==4);
	gen referrer_it = (referrer_jobtype ==5);
	gen referrer_ag = (referrer_jobtype ==6);
	gen referrer_education = (referrer_highedu >= 2);
	gen referrer_salaryM = (referrer_salaryoccurence ==2);
	gen referrer_disposableincome000 = referrer_disposableincome/1000;
	gen referrer_requestedamount000 = referrer_requestedamount/1000;

// DEFINE MACROS;

	macro define controls1 referrer_female referrer_age referrer_education
		referrer_salaryM referrer_disposableincome000 referrer_applicationscore
		referrer_itcscore referrer_itcmissing referrer_requestedamount000
		referrer_requestedterm referrer_gov referrer_clean 
		referrer_secure referrer_retail referrer_it referrer_ag;

// RUN ANALYSIS;
		
	xi: reg app1 $controls1;
	estimates store R1;
	xi: reg apprep $controls1;
	estimates store R2;
	xi: reg repapp $controls1;
	estimates store R3;
	xi: reg rep $controls1;
	estimates store R4;

// EXPORT ESTIMATES;

	estout R1 R2 R3 R4 using "$tables/Table2.xls", cells(b se(par) _star) replace;
	
****************************************************************;
*                     REFERRALS : TABLE 3                      *;   
*    BALANCE OF REFERRER CHARACTERISTICS: EX POST TREATMENTS   *;
****************************************************************;  

	#delimit ;

// GENERATE NEW VARIABLES; 

	gen referred_gov = (referred_jobtype ==1);
	gen referred_clean = (referred_jobtype ==2);
	gen referred_secure = (referred_jobtype ==3);
	gen referred_retail = (referred_jobtype ==4);
	gen referred_it = (referred_jobtype ==5);
	gen referred_ag = (referred_jobtype ==6);
	gen referred_education = (referred_highedu >= 2);
	gen referred_salaryM = (referred_salaryoccurence ==2);
	gen referred_disposableincome000 = referred_disposableincome/1000;
	gen referred_requestedamount000 = referred_requestedamount/1000;
	gen referred_itcmissing = (referred_itcscore ==. |referred_itcscore ==.a |
		referred_itcscore ==.b |referred_itcscore ==.c |referred_itcscore ==.d);
	replace referred_itcscore = 0 if referred_itcmissing ==1;

// DEFINE MACROS;

	macro define controls2  referred_female referred_age referred_education 
			referred_salaryM referred_disposableincome000 referred_applicationscore
			referred_itcscore referred_itcmissing referred_requestedamount000
			referred_requestedterm referred_gov referred_clean 
			referred_secure referred_retail referred_it referred_ag;

	macro define controls3 referred_female referred_age referred_education 
			referred_salaryM referred_disposableincome000
			referred_itcscore referred_itcmissing referred_requestedamount000 
			referred_requestedterm referred_gov referred_clean 
			referred_secure referred_retail referred_it referred_ag;

// RUN ANALYSIS;

	xi: reg apprep $controls2 if (treatment ==1| treatment ==2) & loan ==1;
	estimates store D1;
	xi: reg rep $controls2 if (treatment ==3 | treatment ==4) & loan ==1;
	estimates store D2;
	xi: reg rep $controls3 if (treatment ==3 | treatment ==4) & loan ==1;
	estimates store D3;
	xi: reg rep $controls2 if (treatment ==3 | treatment ==4) & loan ==1 & post ==0;
	estimates store D4;
	
	
// EXPORT RESULTS; 
	
	estout D1 D2 D3 D4 using "$tables/Table3.xls", cells(b se(par) _star)  replace;
	
***********************************************************;
*                   REFERRALS : TABLE 4                   *;   
*    EX ANTE TREATMENTS ON REFERRED CHARACTERISTICS       *;
***********************************************************;

	#delimit ;

// GENERATE NEW VARIABLES; 

	replace relationship =. if relationship ==4 | relationship == 9;
	gen incentive = (treatment ==3 | treatment ==4);

// RUN ANALYSIS;

	mlogit relationship incentive, b(2);
	
	#delimit cr

*************************************;
*     REFERRALS : TABLE 5           *;  
*    KEY OUTCOME VARIABLES          *;
*************************************;

// DEFINE LOCAL

	local lefthandside interest repaid portion charged_off

// GENERATE NEW VARIABLES 

	gen enforcement = (treatment ==2 | treatment == 3)
	gen selection = (treatment == 3 | treatment ==4)	
	gen es = enforcement*selection

// RUN ANALYSIS

	foreach LHS of loc lefthandside{
		*row 1
		ttest `LHS' if (treatment == 4 |treatment ==1), by(treatment) unequal
		*row 2
		ttest `LHS' if (treatment == 2 |treatment ==3), by(treatment) unequal
		*column 1
		ttest `LHS' if (treatment == 2 |treatment ==1), by(treatment) unequal
		*column 2
		ttest `LHS' if (treatment == 3 |treatment ==4), by(treatment) unequal
		reg `LHS' enforcement selection es, robust
	} 

****************************************
*       REFERRALS : TABLE 6            *    
*    OLS WITHOUT THE CONTROLS          *
**************************************** 

// RUN ANALYSIS

	foreach LHS of loc lefthandside {
		reg `LHS' enforcement selection, robust
	}

*****************************************
*        REFERRALS : TABLE A1           *    
*    ENFORCEMENT EFFECTS: REFERRER      *
*****************************************  

// DEFINE MACROS

	#delimit ;

	macro define controls referrer_female referrer_age i.referrer_highedu 
			i.referrer_jobtype i.referrer_salaryoccurence referrer_disposableincome referrer_disposableincome2  
			referrer_applicationscore postr appscorepostr referrer_requestedamount referrer_requestedterm 
			i.referrer_branchname i.yearmonthr referrer_itcscore referrer_itcmissing;
		
	#delimit cr

	local lefthandside interest repaid portion charged_off
 
// RUN PANEL A ANALYSIS

	foreach LHS of loc lefthandside {
		xi: xtreg `LHS' treatment $controls if treatment ==1 | treatment ==2, fe i(referrer_branchname)
		estimates store Enforce1R`LHS'
	}
		
// EXPORT PANEL A ESTIMATES

	estout Enforce1Rinterest Enforce1Rrepaid Enforce1Rportion Enforce1Rcharged_off using "$tables/TableA1.xls", cells(b se(par) _star)  replace
	
// RUN PANEL B ANALYSIS

	foreach LHS of loc lefthandside {
		xi: xtreg `LHS' treatment $controls if treatment ==3 | treatment ==4, fe i(referrer_branchname)
		estimates store Enforce2R`LHS'
	}
	
// EXPORT PANEL B ESTIMATES
	
	estout Enforce2Rinterest Enforce2Rrepaid Enforce2Rportion Enforce2Rcharged_off using "$tables/TableA1b.xls", cells(b se(par) _star)  replace


***************************************
*         REFERRALS : TABLE A2        *    
*    ENFORCEMENT EFFECTS: REFERRED    *
***************************************  

// DEFINE MACROS 
	#delimit ;
	macro define controls2 referred_female referred_age referred_age2 i.referred_highedu 
				i.referred_jobtype i.referred_salaryoccurence referred_requestedamount referred_disposableincome referred_disposableincome2 
				referred_applicationscore post appscorepost referred_requestedterm 
				i.referred_app_year i.referred_app_month referred_itcscore referred_itcmissing i.referred_branchname;
	#delimit cr

	local lefthandside interest repaid portion charged_off

// RUN PANEL A ANALYSIS

	foreach LHS of loc lefthandside {
		xi: xtreg `LHS' treatment $controls2  if treatment ==1 | treatment ==2, fe i(referred_branchname) robust
		estimates store Enforce1D`LHS'
	}

// EXPORT PANEL A ESTIMATES	
	
	estout Enforce1Dinterest Enforce1Drepaid Enforce1Dportion Enforce1Dcharged_off using "$tables/TableA2.xls", cells(b se(par) _star)  replace
	
// RUN PANEL B ANALYSIS
	
	foreach LHS of loc lefthandside {
		xi: xtreg `LHS' treatment $controls2  if treatment ==3 | treatment ==4, fe i(referred_branchname) robust
		estimates store Enforce2D`LHS'
	}

// EXPORT PANEL B ESTIMATES
	
	estout Enforce2Dinterest Enforce2Drepaid Enforce2Dportion Enforce2Dcharged_off using "$tables/TableA2b.xls", cells(b se(par) _star)  replace

	
******************************
*    REFERRALS : TABLE A3    *    
*     SELECTION EFFECTS      *
******************************

// DEFINE MACROS
	
	#delimit ;
	macro define controls referrer_female referrer_age i.referrer_highedu 
				i.referrer_jobtype i.referrer_salaryoccurence referrer_disposableincome referrer_disposableincome2  
				referrer_applicationscore postr appscorepostr referrer_requestedamount referrer_requestedterm 
				i.referrer_branchname i.yearmonthr referrer_itcscore referrer_itcmissing;
		
	#delimit cr

	local lefthandside interest repaid portion charged_off
	
// RUN PANEL A ANALYSIS

	foreach LHS of loc lefthandside {
		xi: xtreg `LHS' treatment $controls if treatment ==1 | treatment ==4, fe i(referrer_branchname)
		estimates store select1R`LHS'
	}

// EXPORT PANEL A ESTIMATES 

	estout select1Rinterest select1Rrepaid select1Rportion select1Rcharged_off using "$tables/TableA3.xls", cells(b se(par) _star)  replace

// RUN PANEL B ANALYSIS

	foreach LHS of loc lefthandside {
		xi: xtreg `LHS' treatment $controls if treatment ==2 | treatment ==3, fe i(referrer_branchname)
		estimates store select2R`LHS'
}

// EXPORT PANEL B ESTIMATES 

	estout select2Rinterest select2Rrepaid select2Rportion select2Rcharged_off using "$tables/TableA3b.xls", cells(b se(par) _star)  replace
	
************************************************
*             REFERRALS : TABLE A4             *    
*    ENFORCEMENT & SELECTION EFFECTS IMPACT    *
************************************************   

// DEFINE MACROS

	#delimit ;
	macro define controls referrer_female referrer_age i.referrer_highedu 
				i.referrer_jobtype i.referrer_salaryoccurence referrer_disposableincome referrer_disposableincome2  
				referrer_applicationscore postr appscorepostr referrer_requestedamount referrer_requestedterm 
				i.referrer_branchname i.yearmonthr referrer_itcscore referrer_itcmissing;
	#delimit cr

	local lefthandside interest repaid portion charged_off

// RUN ANALYSIS

	foreach LHS of loc lefthandside {
		xi: reg `LHS' enforcement selection $controls, robust
		estimates store EF`LHS'
	}

// EXPORT ESTIMATES

	estout EFinterest EFrepaid EFportion EFcharged_off using "$tables/TableA4.xls", cells(b se(par) _star) replace
	
// END OF ANALYSIS

// CLOSE LOG FILE

log close 
