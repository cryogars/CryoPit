// App start — runs once the whole script is parsed. Everything above is
// definitions; this is the only top-level execution block.
startWithEmptyBoxes();
try{if(localStorage.getItem('cryopit-index-collapsed')==='1')toggleIndex(true);}catch(e){}
_syncSectionsButton();   // a phone opens with the drawer closed
initTableEnterNavigation(); initKeyboardAway(); initNumberFields(); initTablePaste(); initCoordPaste(); initGrainPicker();
buildInst(); initCollapse(); initFormAutosave(); initDraftWatch(); initPitId(); initProfileAutoDraw(); initTempChart(); initPhotoView(); initSectionSpy(); tick(); restoreDraft(); initWorkspace(); loadEarlierPits(); drawMini(); refreshAttachUI();
if(typeof initAttachmentOutbox==='function')initAttachmentOutbox();
