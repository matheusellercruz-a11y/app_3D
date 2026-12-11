;;; =============================================================================
;;; PipeTrack 4D - exporta os sólidos 3D de um DWG (AutoCAD Core Console)
;;;   (pt-exportar "<pasta de saída>" "<prefixo>")
;;; Saída:
;;;   <prefixo>_solidos.csv   idx;handle;layer;cor_aci;cor_rgb;stl;bloco  (um sólido por linha;
;;;                           bloco = 1 quando o sólido veio de um bloco explodido)
;;;   <prefixo>_<idx>.stl     malha de cada sólido (STLOUT)
;;;   <prefixo>_offset.txt    deslocamento aplicado (o STLOUT exige coordenadas positivas)
;;;   log.txt                 andamento
;;; O desenho é alterado só na memória (blocos explodidos, layers destravadas, deslocamento)
;;; e descartado no final do script (QUIT / Y): o DWG original não é modificado.
;;; Sem ActiveX (vla-*), que o accoreconsole não oferece.
;;; =============================================================================
(defun pt-log (s / f) (setq f (open (strcat *pt-dir* "/log.txt") "a")) (write-line s f) (close f))

(defun pt-cor (d / c lay)
  (setq c (cdr (assoc 62 d)))
  (if (or (null c) (= c 256) (= c 0))
    (progn (setq lay (tblsearch "LAYER" (cdr (assoc 8 d)))) (setq c (abs (cdr (assoc 62 lay))))))
  c)

(defun pt-explodir (/ ss guard)
  (setq guard 0)
  (setvar "QAFLAGS" 1)
  (while (and (setq ss (ssget "_X" '((0 . "INSERT") (410 . "Model")))) (< guard 8))
    (pt-log (strcat "explodindo " (itoa (sslength ss)) " blocos"))
    (command "_.EXPLODE" ss "")
    (setq guard (1+ guard)))
  (setvar "QAFLAGS" 0))

(defun pt-exportar (dir tag / ss i e d nome tc offs f diretos)
  (setq *pt-dir* dir)
  (setq *error* (lambda (m) (pt-log (strcat "ERRO: " m))))
  (pt-log "inicio")
  (setvar "FILEDIA" 0) (setvar "CMDECHO" 0)
  (setvar "TILEMODE" 1)                                   ; o DWG pode abrir numa aba de layout
  (command "_.-LAYER" "_U" "*" "_T" "*" "_ON" "*" "")     ; travadas/congeladas impedem EXPLODE e MOVE
  ;; sólidos desenhados direto no modelo (os que vierem de blocos são acessórios)
  (setq diretos nil ss (ssget "_X" '((0 . "3DSOLID") (410 . "Model"))) i 0)
  (if ss (repeat (sslength ss) (setq diretos (cons (cdr (assoc 5 (entget (ssname ss i)))) diretos) i (1+ i))))
  (pt-explodir)
  ;; deslocamento fixo para o octante positivo (precisão < 0,01 mm no STL)
  (setq offs (list 100000.0 100000.0 100000.0))
  (command "_.MOVE" (ssget "_X" '((410 . "Model"))) "" '(0.0 0.0 0.0) offs)
  (setq f (open (strcat dir "/" tag "_offset.txt") "w"))
  (write-line (strcat (rtos (car offs) 2 4) ";" (rtos (cadr offs) 2 4) ";" (rtos (caddr offs) 2 4)) f)
  (close f)
  (setq ss (ssget "_X" '((0 . "3DSOLID") (410 . "Model"))))
  (pt-log (strcat "solidos " (if ss (itoa (sslength ss)) "0")))
  (setq f (open (strcat dir "/" tag "_solidos.csv") "w"))
  (write-line "idx;handle;layer;cor_aci;cor_rgb;stl;bloco" f)
  (setq i 0)
  (if ss
    (repeat (sslength ss)
      (setq e (ssname ss i) d (entget e))
      (setq nome (strcat tag "_" (itoa i) ".stl"))
      ;; facetamento fino nos sólidos do modelo (tubulação, estrutura); grosso nos que vieram de blocos
      (setvar "FACETRES" (if (member (cdr (assoc 5 d)) diretos) 4 0.5))
      (if (= 0 (rem i 200)) (pt-log (strcat "stl " (itoa i))))
      (command "_.STLOUT" e "" "_N" (strcat dir "/" nome))
      (setq tc (cdr (assoc 420 d)))
      (write-line (strcat (itoa i) ";" (cdr (assoc 5 d)) ";" (cdr (assoc 8 d)) ";" (itoa (pt-cor d)) ";"
                          (if tc (itoa tc) "") ";" nome ";" (if (member (cdr (assoc 5 d)) diretos) "0" "1")) f)
      (setq i (1+ i))))
  (close f)
  (pt-log (strcat "fim " (itoa i)))
  (princ))
