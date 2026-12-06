# Copyright (c) 2023-2026 Intermodulation Products AB

"""Entry point for controlling the Metronomo hardware."""

import re
import socket
from importlib import metadata
from types import TracebackType
from typing import Self

import grpc

from ._rpc import metronomo_pb2 as mty
from ._rpc import metronomo_pb2_grpc as mrpc
from .utils import eprint_error

try:
    __version__ = metadata.version("intermod-metronomo")
except metadata.PackageNotFoundError:  # running from a source tree without installing
    __version__ = "0.0.0+unknown"
VERSION = __version__

_DEFAULT_PORT = 7879
_FW_NAME = "metronomo"
_FW_VER = "0.2.2"


def _parse_version(version: str) -> tuple[int, int, int] | None:
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    if match is None:
        return None
    major, minor, patch = match.groups()
    return (int(major), int(minor), int(patch))


class Metronomo:
    def __init__(
        self,
        address: str,
        port: int = _DEFAULT_PORT,
        *,
        err_on_ver_mismatch: bool = True,
    ):
        r"""A handle to the Metronomo hardware.

        Warning:
            This class is designed to be instantiated with Python's
            :ref:`with statement <python:with>`, see Examples section.

        Args:
            address: IP address or hostname of the hardware
            port: port number of the server running on the hardware, default to factory setting
                ``7879``
            err_on_ver_mismatch: if ``True`` (default), raise an exception if the firmware version
                on the hardware does not match the version expected by this API. Set to ``False`` to
                instead just print a warning message.

        Raises:
            RuntimeError: if the version of the API is incompatible with the version of the
                firmware running on Metronomo

        Examples:
            Connect to Metronomo, select external reference clock, wait for a lock, and output a
            synchronization pulse:

            >>> from metronomo import Metronomo
            >>> with Metronomo("172.23.40.1") as mtr:
            >>>     mtr.set_ref_external(10e6)
            >>>     mtr.wait_for_lock()
            >>>     mtr.sync_out()
        """
        # grpc doesn't seem to resolve .local domains, so do the resolution ourselves
        # limit output to IPv4 TCP
        (_family, _type, _proto, _canonname, _sockaddr) = socket.getaddrinfo(
            host=address,
            port=port,
            family=socket.AF_INET,
            type=socket.SOCK_STREAM,
            proto=socket.IPPROTO_TCP,
        )[0]
        target = f"{_sockaddr[0]:s}:{_sockaddr[1]:d}"

        self._channel = grpc.insecure_channel(target)
        self._stub = mrpc.MetronomoStub(self._channel)

        idn = self._idn()
        self._fw_ver = idn.version
        if idn.name != _FW_NAME:
            raise RuntimeError(f"expected to connect to {_FW_NAME}, got {idn.name} instead")
        if idn.version != _FW_VER:
            msg = f"expected firmware version {_FW_VER}, got {idn.version} instead"
            if err_on_ver_mismatch:
                raise RuntimeError(msg)
            else:
                msg += ". Things might not work as expected!"
                eprint_error("WARN", msg, warn=True, inline=True)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the connection to Metronomo.

        This method is called automatically upon exit from a :ref:`with block <python:with>`.
        """
        self._channel.close()

    def _try(self, rpc, arg):
        try:
            return rpc(arg)
        except grpc.RpcError as err:
            # errors raised by unary calls also implement grpc.Call
            if isinstance(err, grpc.Call) and err.code() is grpc.StatusCode.INTERNAL:
                err_str = (
                    f"\x1b[1;31m{' SERVER ERROR ':-^80}\x1b[0m"
                    f"\n{err.details()}\n"
                    f"\x1b[1;31m{'':-^80}\x1b[0m"
                )
                raise RuntimeError(f"got errors from Metronomo, check the log below\n{err_str:s}")
            else:
                raise

    def _idn(self) -> mty.IdnRet:
        resp: mty.IdnRet = self._try(self._stub.Idn, mty.IdnArg())
        return resp

    def get_firmware_version(self) -> str:
        """Version of the firmware running on Metronomo."""
        reply = self._idn()
        return reply.version

    def _require_fw(self, min_ver: str, feature: str) -> None:
        """Raise if the connected firmware is older than ``min_ver``.

        Only relevant when the connection was opened with ``err_on_ver_mismatch=False``.
        """
        have = _parse_version(self._fw_ver)
        need = _parse_version(min_ver)
        assert need is not None
        if have is None or have < need:
            raise RuntimeError(
                f"{feature} requires firmware version {min_ver} or later, "
                f"but Metronomo is running version {self._fw_ver}"
            )

    def _echo(self, value: int) -> int:
        resp: mty.EchoRet = self._try(self._stub.Echo, mty.EchoArg(value=value))
        return resp.value

    def sleep(self, secs: float):
        """Tell Metronomo to sleep for ``secs`` seconds.

        Like :func:`time.sleep`, except the sleep is done on Metronomo rather than on the local
        computer.

        Args:
            secs: duration of sleep in seconds
        """
        _resp: mty.SleepRet = self._try(self._stub.Sleep, mty.SleepArg(seconds=secs))

    def _clk_reset(self):
        """Perform a software reset of the LMK04832 chip, i.e. assert the RESET bit.

        The clock configuration is be clearead, no outputs are active. Use :meth:`reset` for
        "resetting" to a working default configuration.

        See also:
            reset
        """
        _resp: mty.ClkResetRet = self._try(self._stub.ClkReset, mty.ClkResetArg())

    def _clk_program(self):
        """Program the LMK04832 with the default configuration.

        Will perform a software reset first.
        """
        _resp: mty.ClkProgramRet = self._try(self._stub.ClkProgram, mty.ClkProgramArg())

    def reset(self):
        """Reset the clocks to the default configuration.

        The output clock frequency is reset to the default saved with :meth:`set_out_clk_freq` and
        ``persist=True``, or to the factory default if none was saved.
        """
        self._clk_program()

    def _clk_ref(self, external: bool, frequency: float) -> float:
        resp: mty.ClkRefRet = self._try(
            self._stub.ClkRef,
            mty.ClkRefArg(
                external=external,
                frequency=frequency,
            ),
        )
        return resp.frequency

    def set_ref_internal(self) -> float:
        """Program Metronomo to use the internal reference clock.

        Returns:
            the internal reference clock frequency in hertz

        Examples:
            >>> mtr.set_ref_internal()
            10000000.0

        """
        return self._clk_ref(False, 0.0)

    def set_ref_external(self, ref_freq: float = 10e6) -> float:
        """Program Metronomo to use an external reference clock.

        Args:
            ref_freq: frequency in Hz of the external reference, default 10 MHz

        Returns:
            the reference clock frequency that was configured, in hertz

        Notes:
            Not all reference clock frequencies are supported. If the user requests an unsupported
            clock frequency, it will be rounded to the nearest supported frequency. The frequency
            that is actually programmed is returned.

        Examples:
            100 MHz is a supported frequency

            >>> mtr.set_ref_external(100e6)
            100000000.0

            17 MHz is not supported, rounded to 15 MHz

            >>> mtr.set_ref_external(17e6)
            15000000.0
        """
        return self._clk_ref(True, ref_freq)

    def _set_sysref_mode(self, mode: mty.SysrefMode):
        _resp: mty.SetSysrefModeRet = self._try(
            self._stub.SetSysrefMode, mty.SetSysrefModeArg(mode=mode)
        )

    def _set_sysref_continuous(self):
        self._set_sysref_mode(mty.SYSREF_MODE_CONTINUOUS)

    def _set_sysref_pulser(self):
        self._set_sysref_mode(mty.SYSREF_MODE_PULSER)

    def get_out_clk_freq(self) -> float:
        """Get current frequency of all output clocks.

        Returns:
            the current output clock frequency, in hertz

        Raises:
            RuntimeError: if Metronomo is running firmware older than 0.2.2

        Notes:
            Requires firmware version 0.2.2 or later.
        """
        # older firmware would interpret the empty request as setting 0 Hz
        self._require_fw("0.2.2", "get_out_clk_freq()")
        resp: mty.ClkOutFreqRet = self._try(self._stub.ClkOutFreq, mty.ClkOutFreqArg())
        return resp.frequency

    def set_out_clk_freq(self, out_freq: float, *, persist: bool = False) -> float:
        """Set frequency of all output clocks.

        Args:
            out_freq: output clock frequency in hertz
            persist: if ``True``, also save the configured frequency (i.e. the return value, after
                rounding) as the new default output frequency. The default is applied at startup
                and by :meth:`reset`. Requires firmware version 0.2.2 or later.

        Returns:
            the output clock frequency that was configured, in hertz

        Raises:
            ValueError: if ``out_freq`` is not a positive number
            RuntimeError: if ``persist=True`` and Metronomo is running firmware older than 0.2.2

        Notes:
            Not all output clock frequencies are supported. If the user requests an unsupported
            clock frequency, it will be rounded to the nearest supported frequency. The frequency
            that is actually programmed is returned.

        Examples:
            1 GHz is a supported frequency

            >>> mtr.set_out_clk_freq(1e9)
            1000000000.0

            700 MHz is not supported, rounded to 750 MHz

            >>> mtr.set_out_clk_freq(700e6)
            750000000.0
        """
        # 0.0 is what the server receives from get_out_clk_freq(), so it must never mean "set";
        # written as `not > 0` so that NaN is rejected too
        if not out_freq > 0:
            raise ValueError(f"output clock frequency must be positive, got {out_freq}")
        if persist:
            # older firmware silently ignores the persist field
            self._require_fw("0.2.2", "set_out_clk_freq(persist=True)")
        resp: mty.ClkOutFreqRet = self._try(
            self._stub.ClkOutFreq,
            mty.ClkOutFreqArg(frequency=out_freq, persist=persist),
        )
        return resp.frequency

    def sync_out(self):
        """Output a synchronization pulse (sysref pulse) on all Sync ports."""
        _resp: mty.SyncOutRet = self._try(self._stub.SyncOut, mty.SyncOutArg())

    def is_locked(self) -> bool:
        """Check whether Metronomo is locked to a reference clock."""
        resp: mty.IsLockedRet = self._try(self._stub.IsLocked, mty.IsLockedArg())
        return resp.locked

    def wait_for_lock(self) -> int:
        """Wait for Metronomo to lock to the reference clock.

        The current thread on the local computer will block until the PLL locks.
        """
        resp: mty.WaitForLockRet = self._try(self._stub.WaitForLock, mty.WaitForLockArg())
        return resp.milliseconds

    def _test_fail(self, value: int) -> None:
        """Test failures on the GRPC server.

        Arg:
            failure code

        Notes:
            - 0: (success)
            - 1: cancelled
            - 2: unknown
            - 3: invalid_argument
            - 4: deadline_exceeded
            - 5: not_found
            - 6: already_exists
            - 7: permission_denied
            - 8: resource_exhausted
            - 9: failed_precondition
            - 10: aborted
            - 11: out_of_range
            - 12: unimplemented
            - 13: internal <-- what we return in case of error
            - 14: unavailable
            - 15: data_loss
            - 16: unauthenticated
            - 17..: (trigger a panic!)

        See also:
            https://github.com/grpc/grpc/blob/master/doc/statuscodes.md#status-codes-and-their-use-in-grpc

        :meta private:
        """
        _resp: mty.TestFailRet = self._try(self._stub.TestFail, mty.TestFailArg(value=value))
