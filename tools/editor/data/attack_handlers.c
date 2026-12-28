// === FUN_00147f20 @ 00147f20 ===

/* WARNING: Globals starting with '_' overlap smaller symbols at the same address */

float10 FUN_00147f20(void)

{
  float fVar1;
  int iVar2;
  int iVar3;
  int iVar4;
  
  FUN_00147620();
  FUN_000bc150(*(undefined4 *)(DAT_005fe9e0 + 0x1b0),1,0);
  FUN_000bc150(*(undefined4 *)(DAT_005fe9e0 + 0x1b0),*(int *)(DAT_005fe9e0 + 0x2d8) + 8,0);
  iVar2 = FUN_00075af0();
  if ((iVar2 == 0) || (*(int *)(DAT_005fe9e0 + 0x214) != 0x6001)) {
    iVar2 = *(int *)(*(int *)(DAT_005fe9e0 + 0x2dc) + 4);
    iVar3 = FUN_00071630();
    if (iVar3 == 2) {
      FUN_00073bb0();
      FUN_00073ac0(0x1300);
    }
    switch(*(undefined4 *)(DAT_005fe9e0 + 0x1ac)) {
    case 0:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 2) {
        FUN_0008af10(&DAT_003f6b98);
      }
      break;
    case 1:
      FUN_0008af10(&DAT_003f694c);
      break;
    case 3:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 2) {
        FUN_0008af10(&DAT_003f6a7c);
      }
      break;
    case 4:
      FUN_0008af10(&DAT_003f67b0);
      break;
    case 5:
      FUN_0008af10(&DAT_003f6680);
      break;
    case 6:
      FUN_0008af10(&DAT_003f6714);
      break;
    case 7:
      FUN_0008af10(&DAT_003f6834);
      break;
    case 8:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 2) {
        FUN_0008af10(&DAT_003f68d0);
      }
      break;
    case 9:
      FUN_0008af10(&DAT_003f657c);
      break;
    case 10:
      FUN_0008af10(&DAT_003f64e8);
      break;
    case 0xb:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 5) {
        FUN_0008af10(&DAT_003f6614);
      }
      break;
    case 0xc:
      if ((*(int *)(DAT_005fe9d4 + 0x220) < 5) && (iVar4 = FUN_00148380(), iVar4 == 1)) {
        FUN_0008af10(&DAT_003f69c8);
      }
      break;
    case 0xe:
      FUN_0008af10(&DAT_003f71c8);
      break;
    case 0xf:
      FUN_0008af10(&DAT_003f6f6c);
      break;
    case 0x10:
      FUN_0008af10(&DAT_003f7018);
      break;
    case 0x12:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 2) {
        FUN_0008af10(&DAT_003f7148);
      }
      break;
    case 0x13:
      FUN_0008af10(&DAT_003f6ca4);
      break;
    case 0x14:
      FUN_0008af10(&DAT_003f6ec0);
      break;
    case 0x15:
      FUN_0008af10(&DAT_003f6b00);
      break;
    case 0x16:
      if ((*(uint *)(DAT_005fe9d4 + 0x214) & 0x400) == 0) {
        FUN_0008af10(&DAT_003f6e40);
      }
      break;
    case 0x17:
      FUN_0008af10(&DAT_003f70b0);
      break;
    case 0x18:
      FUN_0008af10(&DAT_003f7274);
      break;
    case 0x19:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 2) {
        FUN_0008af10(&DAT_003f7310);
      }
      break;
    case 0x1a:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 2) {
        FUN_0008af10(&DAT_003f7310);
      }
      break;
    case 0x1b:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 1) {
        if (*(int *)(DAT_005fe9e0 + 0x704) == 1) {
          FUN_0008af10(&DAT_003f6d40);
        }
        else {
          FUN_0008af10(&DAT_003f6d28);
        }
      }
      break;
    case 0x1c:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 2) {
        FUN_0008af10(&DAT_003f6c2c);
      }
      break;
    case 0x1d:
      FUN_0008af10(&DAT_003f7400);
    }
    iVar2 = iVar2 + 0xf0 + iVar3 * 8;
    FUN_001483a0(iVar2,iVar3);
    FUN_00147dc0();
    if (iVar3 == 2) {
      FUN_00073ac0(0x1300);
    }
    FUN_00149ed0(iVar2);
    *(undefined4 *)(DAT_005fe9c4 + 0x44) = 0x3f800000;
    fVar1 = DAT_00380b08;
  }
  else {
    (**(code **)(*DAT_005ff3d4 + 0x24))(FUN_00145fa0,0);
    fVar1 = _DAT_00381024;
  }
  return (float10)fVar1;
}


// === FUN_00148410 @ 00148410 ===

/* WARNING: Globals starting with '_' overlap smaller symbols at the same address */

float10 FUN_00148410(void)

{
  float fVar1;
  int iVar2;
  int iVar3;
  undefined4 uVar4;
  
  FUN_00147620();
  FUN_000bc150(*(undefined4 *)(DAT_005fe9e0 + 0x1b0),2,0);
  FUN_000bc150(*(undefined4 *)(DAT_005fe9e0 + 0x1b0),*(int *)(DAT_005fe9e0 + 0x2d8) + 8,0);
  iVar2 = FUN_00075af0();
  if ((iVar2 == 0) || (*(int *)(DAT_005fe9e0 + 0x214) != 0x6001)) {
    iVar2 = *(int *)(*(int *)(DAT_005fe9e0 + 0x2dc) + 4) + 0x118;
    iVar3 = FUN_00071630();
    if (iVar3 == 2) {
      FUN_00073bb0();
      FUN_00073ac0(0x1200);
    }
    uVar4 = *(undefined4 *)(DAT_005fe9e0 + 0x1ac);
    switch(uVar4) {
    case 0:
      FUN_0008af10(&DAT_003f6be8);
      break;
    case 1:
      FUN_0008af10(&DAT_003f6964);
      break;
    case 3:
      FUN_0008af10(&DAT_003f6ab0);
      break;
    case 4:
      FUN_0008af10(&DAT_003f67d0);
      break;
    case 5:
      FUN_0008af10(&DAT_003f66c8);
      break;
    case 6:
      FUN_0008af10(&DAT_003f672c);
      break;
    case 7:
      FUN_0008af10(&DAT_003f6860);
      break;
    case 9:
      FUN_0008af10(&DAT_003f65b0);
      break;
    case 10:
      if ((*(uint *)(DAT_005fe9d4 + 0x214) & 0x400) == 0) {
        FUN_0008af10(&DAT_003f6500);
      }
      break;
    case 0xb:
      FUN_0008af10(&DAT_003f6648);
      break;
    case 0xc:
      FUN_0008af10(&DAT_003f69e8);
      break;
    case 0xe:
      FUN_0008af10(&DAT_003f71f4);
      break;
    case 0xf:
      FUN_0008af10(&DAT_003f6fa0);
      break;
    case 0x10:
      FUN_0008af10(&DAT_003f7030);
      break;
    case 0x13:
      FUN_0008af10(&DAT_003f6cbc);
      break;
    case 0x14:
      FUN_0008af10(&DAT_003f6ef0);
      break;
    case 0x15:
      FUN_0008af10(&DAT_003f6b34);
      break;
    case 0x16:
      FUN_0008af10(&DAT_003f6e78);
      break;
    case 0x17:
      FUN_0008af10(&DAT_003f7100);
      break;
    case 0x18:
      FUN_0008af10(&DAT_003f72a8);
      break;
    case 0x19:
      FUN_0008af10(&DAT_003f7358);
      break;
    case 0x1a:
      FUN_0008af10(&DAT_003f7358);
      break;
    case 0x1b:
      if (*(int *)(DAT_005fe9e0 + 0x704) == 1) {
        FUN_0008af10(&DAT_003f6d8c);
      }
      else {
        FUN_0008af10(&DAT_003f6d58);
      }
      break;
    case 0x1c:
      FUN_0008af10(&DAT_003f6c44);
      break;
    case 0x1d:
      FUN_0008af10(&DAT_003f7440);
    }
    iVar2 = iVar2 + iVar3 * 8;
    FUN_00147dc0(uVar4,iVar2);
    if (iVar3 == 2) {
      FUN_00073ac0(0x1200);
    }
    FUN_001483a0(iVar2,iVar3);
    FUN_00149ed0(iVar2);
    fVar1 = DAT_00380b08;
  }
  else {
    (**(code **)(*DAT_005ff3d4 + 0x24))(FUN_00145fa0,0);
    fVar1 = _DAT_00381024;
  }
  return (float10)fVar1;
}


// === FUN_001487a0 @ 001487a0 ===

/* WARNING: Globals starting with '_' overlap smaller symbols at the same address */

float10 FUN_001487a0(void)

{
  int iVar1;
  int iVar2;
  float10 fVar3;
  
  FUN_00147620();
  FUN_000bc150(*(undefined4 *)(DAT_005fe9e0 + 0x1b0),3,0);
  FUN_000bc150(*(undefined4 *)(DAT_005fe9e0 + 0x1b0),*(int *)(DAT_005fe9e0 + 0x2d8) + 8,0);
  *(undefined4 *)(DAT_005fe9e0 + 0x1c4) = 1;
  iVar1 = FUN_00075af0();
  if ((iVar1 == 0) || (*(int *)(DAT_005fe9e0 + 0x214) != 0x6001)) {
    iVar1 = *(int *)(*(int *)(DAT_005fe9e0 + 0x2dc) + 4);
    iVar2 = FUN_00071630();
    if (iVar2 == 2) {
      FUN_00073bb0();
      FUN_00073ac0(0x1300);
    }
    switch(*(undefined4 *)(DAT_005fe9e0 + 0x1ac)) {
    case 0:
      FUN_0008af10(&DAT_003f6c00);
      break;
    case 1:
      FUN_0008af10(&DAT_003f699c);
      break;
    case 3:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 2) {
        FUN_0008af10(&DAT_003f6ad0);
      }
      break;
    case 4:
      FUN_0008af10(&DAT_003f67e8);
      break;
    case 6:
      FUN_0008af10(&DAT_003f6744);
      break;
    case 7:
      FUN_0008af10(&DAT_003f689c);
      break;
    case 8:
      FUN_0008af10(&DAT_003f6918);
      break;
    case 9:
      FUN_0008af10(&DAT_003f65c8);
      break;
    case 10:
      FUN_0008af10(&DAT_003f6534);
      break;
    case 0xc:
      FUN_0008af10(&DAT_003f6a38);
      break;
    case 0xe:
      FUN_0008af10(&DAT_003f7228);
      break;
    case 0xf:
      if (*(int *)(DAT_005fe9d4 + 0x220) < 5) {
        FUN_0008af10(&DAT_003f6fe8);
      }
      break;
    case 0x10:
      FUN_0008af10(&DAT_003f7064);
      break;
    case 0x12:
      FUN_0008af10(&DAT_003f7160);
      break;
    case 0x13:
      FUN_0008af10(&DAT_003f6cf0);
      break;
    case 0x15:
      FUN_0008af10(&DAT_003f6b68);
      break;
    case 0x16:
      FUN_0008af10(&DAT_003f6e90);
      break;
    case 0x17:
      FUN_0008af10(&DAT_003f7118);
      break;
    case 0x18:
      FUN_0008af10(&DAT_003f72c0);
      break;
    case 0x19:
      FUN_0008af10(&DAT_003f7388);
      break;
    case 0x1a:
      FUN_0008af10(&DAT_003f7388);
      break;
    case 0x1b:
      FUN_0008af10(&DAT_003f6dc0);
      break;
    case 0x1c:
      FUN_0008af10(&DAT_003f6c5c);
      break;
    case 0x1d:
      FUN_0008af10(&DAT_003f7458);
    }
    iVar1 = iVar1 + 0x140 + iVar2 * 8;
    FUN_001483a0(iVar1,iVar2);
    FUN_00147dc0();
    if (iVar2 == 2) {
      FUN_00073ac0(0x1300);
    }
    FUN_00149ed0(iVar1);
    fVar3 = (float10)DAT_00380b08;
  }
  else {
    iVar1 = FUN_000753d0();
    if (iVar1 == 0) {
      (**(code **)(*DAT_005ff3d4 + 0x24))(FUN_00146ef0,0);
      fVar3 = (float10)_DAT_00381024;
    }
    else {
      (**(code **)(*DAT_005ff3d4 + 0x24))(FUN_00146780,0);
      fVar3 = (float10)_DAT_00381024;
    }
  }
  return fVar3;
}


// === FUN_00148b40 @ 00148b40 ===

/* WARNING: Globals starting with '_' overlap smaller symbols at the same address */

float10 FUN_00148b40(void)

{
  int iVar1;
  int iVar2;
  int iVar3;
  float10 fVar4;
  
  FUN_00147620();
  FUN_000bc150(*(undefined4 *)(DAT_005fe9e0 + 0x1b0),4,0);
  FUN_000bc150(*(undefined4 *)(DAT_005fe9e0 + 0x1b0),*(int *)(DAT_005fe9e0 + 0x2d8) + 8,0);
  iVar1 = FUN_00075af0();
  if ((iVar1 == 0) || (*(int *)(DAT_005fe9e0 + 0x214) != 0x6001)) {
    iVar1 = *(int *)(*(int *)(DAT_005fe9e0 + 0x2dc) + 4);
    iVar2 = FUN_00071630();
    if (iVar2 == 2) {
      FUN_00073bb0();
      FUN_00073ac0(0x1300);
    }
    switch(*(undefined4 *)(DAT_005fe9e0 + 0x1ac)) {
    case 3:
      FUN_0008af10(&DAT_003f6ae8);
      break;
    case 4:
      FUN_0008af10(&DAT_003f6808);
      break;
    case 5:
      FUN_0008af10(&DAT_003f66fc);
      break;
    case 6:
      if ((*(int *)(DAT_005fe9d4 + 0x220) < 5) && (iVar3 = FUN_00148380(), iVar3 == 1)) {
        FUN_0008af10(&DAT_003f6778);
      }
      break;
    case 7:
      FUN_0008af10(&DAT_003f68b4);
      break;
    case 9:
      FUN_0008af10(&DAT_003f65e0);
      break;
    case 10:
      FUN_0008af10(&DAT_003f6564);
      break;
    case 0xb:
      FUN_0008af10(&DAT_003f6668);
      break;
    case 0xc:
      FUN_0008af10(&DAT_003f6a64);
      break;
    case 0xe:
      FUN_0008af10(&DAT_003f7240);
      break;
    case 0xf:
      FUN_0008af10(&DAT_003f7000);
      break;
    case 0x10:
      FUN_0008af10(&DAT_003f7098);
      break;
    case 0x12:
      FUN_0008af10(&DAT_003f7194);
      break;
    case 0x13:
      if ((*(int *)(DAT_005fe9d4 + 0x220) < 2) && (*(int *)(DAT_005fe9d4 + 0x214) != 0x421a)) {
        FUN_0008af10(&DAT_003f6d10);
      }
      break;
    case 0x14:
      FUN_0008af10(&DAT_003f6f38);
      break;
    case 0x15:
      FUN_0008af10(&DAT_003f6b80);
      break;
    case 0x17:
      FUN_0008af10(&DAT_003f7130);
      break;
    case 0x18:
      FUN_0008af10(&DAT_003f72f4);
      break;
    case 0x19:
      if ((*(int *)(DAT_005fe9d4 + 0x220) < 5) && (iVar3 = FUN_00148380(), iVar3 == 1)) {
        FUN_0008af10(&DAT_003f73d0);
      }
      break;
    case 0x1a:
      if ((*(int *)(DAT_005fe9d4 + 0x220) < 5) && (iVar3 = FUN_00148380(), iVar3 == 1)) {
        FUN_0008af10(&DAT_003f73d0);
      }
      break;
    case 0x1b:
      if (*(int *)(DAT_005fe9e0 + 0x704) == 1) {
        FUN_0008af10(&DAT_003f6dec);
      }
      else {
        FUN_0008af10(&DAT_003f6e20);
      }
      break;
    case 0x1c:
      FUN_0008af10(&DAT_003f6c88);
      break;
    case 0x21:
      FUN_0008af10(&DAT_003f6c8c);
    }
    iVar1 = iVar1 + 0x168 + iVar2 * 8;
    FUN_001483a0(iVar1,iVar2);
    FUN_00147dc0();
    if (iVar2 == 2) {
      FUN_00073ac0(0x1300);
    }
    FUN_00149ed0(iVar1);
    fVar4 = (float10)DAT_00380b08;
  }
  else {
    iVar1 = FUN_000753d0();
    if (iVar1 == 0) {
      (**(code **)(*DAT_005ff3d4 + 0x24))(FUN_00146ef0,0);
      fVar4 = (float10)_DAT_00381024;
    }
    else {
      (**(code **)(*DAT_005ff3d4 + 0x24))(FUN_00146780,0);
      fVar4 = (float10)_DAT_00381024;
    }
  }
  return fVar4;
}


