import argparse
import importlib
import traceback, sys # for error reporting

# Entry-point modules are imported lazily inside their ``call_*`` handlers via
# :func:`_import_module`. This keeps the launcher loadable without any optional
# third-party dependencies, so ``--program done`` works as a smoke test in a
# fresh checkout.

STDOUT_COLOR_RED = "\033[31m"
STDOUT_COLOR_RESET = "\033[0m"
STDOUT_COLOR_GREEN = "\033[32m"


def _import_module(flat_name):
    # Lazily import an entry-point module. `flat_name` is the module's dotted
    # path below the launcher package, e.g. 'program_group_variables'. Imports
    # are selected on `__package__` (set reliably by the import system in every
    # case), not `__name__`.
    if __package__:
        # package context: `python -m src.launcher`, or imported via the bundle
        return importlib.import_module('.' + flat_name, package=__package__)
    else:
        # flat context: inlined with no parent package
        return importlib.import_module(flat_name)


def call_group_program(*argcs, **kwargs):
    program_group_variables = _import_module('program_group_variables')
    return program_group_variables.entry_point(*argcs, **kwargs)


def call_spss_read_vars_program(*argcs, **kwargs):
    program_spss_read_vars = _import_module('program_spss_read_vars')
    return program_spss_read_vars.entry_point(*argcs, **kwargs)


def call_test_program(*argcs, **kwargs):
    msg = '''
hello, world! From autoconversion
    '''
    print(msg)
    return True


def call_done_program(*argcs, **kwargs):
    print(f'{STDOUT_COLOR_GREEN}done{STDOUT_COLOR_RESET}')
    return True


run_programs = {
    'group': call_group_program,
    'spss_read_vars': call_spss_read_vars_program,
    'test': call_test_program,
    'done': call_done_program,
}


def main():
    try:
        parser = argparse.ArgumentParser(
            description="Universal caller of autoconversion utilities"
        )
        parser.add_argument(
            '--program',
            choices=dict.keys(run_programs),
            type=str,
            required=True
        )
        args, args_rest = parser.parse_known_args()
        if args.program:
            program = '{arg}'.format(arg=args.program)
            if program in run_programs:
                run_programs[program](args_rest)
            else:
                raise AttributeError('program to run not recognized: {program}'.format(program=args.program))
        else:
            print('program to run not specified')
            raise AttributeError('program to run not specified')
    except Exception as e:
        # the program is designed to be user-friendly
        # that's why we reformat error messages a little bit
        # stack trace is still printed (I even made it longer to 20 steps!)
        # but the error message itself is separated and printed as the last message again

        # for example, I don't write "print('File Not Found!');exit(1);", I just write "raise FileNotFoundErro()"
        print('',file=sys.stderr)
        print('Stack trace:',file=sys.stderr)
        print('',file=sys.stderr)
        traceback.print_exception(e,limit=20)
        print('',file=sys.stderr)
        print('',file=sys.stderr)
        print('',file=sys.stderr)
        print(f'{STDOUT_COLOR_RED}Error:{STDOUT_COLOR_RESET}',file=sys.stderr)
        print('',file=sys.stderr)
        print(f'{STDOUT_COLOR_RED}{e}{STDOUT_COLOR_RESET}',file=sys.stderr)
        print('',file=sys.stderr)
        exit(1)


if __name__ == '__main__':
    main()
